import json
import logging
import re
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Literal, Optional, Type, TypeVar
from pydantic import BaseModel, Field, ValidationError

logger = logging.getLogger("support_coach.llm.provider")

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """Base exception for LLM provider failures."""
    pass


class LLMAuthenticationError(LLMError):
    """Raised when provider credentials are missing or rejected."""
    pass


class LLMTimeoutError(LLMError):
    """Raised when an LLM request exceeds the configured timeout."""
    pass


class LLMRateLimitError(LLMError):
    """Raised when the LLM provider enforces a rate limit."""
    pass


class LLMResponseError(LLMError):
    """Raised when an LLM response is empty, malformed JSON, or fails schema validation."""
    pass


class LLMMessage(BaseModel):
    """Normalized chat message passed to an LLM provider."""
    role: Literal["system", "user", "assistant"]
    content: str = Field(..., min_length=1)


class LLMResponse(BaseModel):
    """Normalized response returned by an LLM provider."""
    content: str
    model: str
    provider: str
    usage: Optional[Dict[str, int]] = None


def extract_json_payload(raw_text: str) -> Any:
    """
    Safely parses a JSON payload from raw LLM text, stripping optional markdown fences
    or surrounding prose if a JSON object/array is embedded.
    """
    if not raw_text or not raw_text.strip():
        raise LLMResponseError("LLM returned an empty response when JSON was expected.")

    cleaned = raw_text.strip()

    # Strip markdown code fences such as ```json ... ```
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # Fallback: extract outermost JSON object
    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidate = cleaned[first_brace:last_brace + 1]
        try:
            return json.loads(candidate)
        except json.JSONDecodeError as exc:
            raise LLMResponseError(f"Malformed JSON in LLM response: {exc}") from exc

    raise LLMResponseError("LLM response did not contain a valid JSON object.")


class BaseLLMProvider(ABC):
    """Abstract base class for async LLM provider integrations."""

    provider_name: str = "base"

    @abstractmethod
    async def generate(
        self,
        messages: List[LLMMessage],
        *,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        """Executes a chat completion request against the underlying provider."""
        raise NotImplementedError

    async def generate_structured(
        self,
        messages: List[LLMMessage],
        response_model: Type[T],
        *,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        max_repair_retries: int = 1,
    ) -> T:
        """
        Requests JSON output from the provider, validates it against `response_model`,
        and performs bounded repair retries if JSON parsing or validation fails.
        """
        conversation = list(messages)
        last_error: Optional[Exception] = None

        for attempt in range(max_repair_retries + 1):
            response = await self.generate(
                conversation,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=True,
            )

            try:
                parsed = extract_json_payload(response.content)
                return response_model.model_validate(parsed)
            except (LLMResponseError, ValidationError) as exc:
                last_error = exc
                logger.warning(
                    "Structured output validation failed on attempt %d/%d (provider=%s, model=%s): %s",
                    attempt + 1,
                    max_repair_retries + 1,
                    self.provider_name,
                    response.model,
                    str(exc),
                )
                if attempt >= max_repair_retries:
                    break

                conversation.append(LLMMessage(role="assistant", content=response.content or "{}"))
                conversation.append(
                    LLMMessage(
                        role="user",
                        content=(
                            "Your previous response was invalid against the required JSON schema. "
                            f"Error: {exc}. "
                            "Return ONLY a valid JSON object matching the exact expected schema."
                        ),
                    )
                )

        raise LLMResponseError(
            f"Failed to produce valid {response_model.__name__} JSON after "
            f"{max_repair_retries + 1} attempt(s): {last_error}"
        )
