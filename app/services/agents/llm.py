import json
import logging
import time
from pathlib import Path
from typing import Type, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings

logger = logging.getLogger("support_coach.agents.llm")
OutputModel = TypeVar("OutputModel", bound=BaseModel)


class LLMConfigurationError(RuntimeError):
    """Raised when an LLM-backed agent is used without valid configuration."""


class LLMRequestError(RuntimeError):
    """Raised when the configured LLM endpoint cannot complete a request."""


class LLMOutputError(RuntimeError):
    """Raised when the LLM returns invalid structured output twice."""


def load_prompt(prompt_name: str) -> str:
    prompt_path = Path(__file__).resolve().parents[3] / "prompts" / prompt_name
    return prompt_path.read_text(encoding="utf-8")


class LLMClient:
    async def complete_json(
        self,
        *,
        agent_name: str,
        system_prompt: str,
        user_payload: dict,
        response_model: Type[OutputModel],
        temperature: float,
    ) -> OutputModel:
        settings = get_settings()
        if settings.LLM_PROVIDER == "none":
            raise LLMConfigurationError(
                "LLM_PROVIDER is 'none'. Configure an OpenAI-compatible endpoint and model to run agents."
            )
        if not settings.LLM_MODEL:
            raise LLMConfigurationError("LLM_MODEL must be configured when LLM agents are enabled.")
        if settings.LLM_PROVIDER not in {"openai-compatible", "ollama"}:
            raise LLMConfigurationError(
                "LLM_PROVIDER must be 'none', 'openai-compatible', or 'ollama'."
            )

        url = settings.LLM_BASE_URL.rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if settings.LLM_API_KEY:
            headers["Authorization"] = "Bearer " + settings.LLM_API_KEY

        user_content = json.dumps(user_payload, ensure_ascii=False)
        validation_feedback = ""
        for attempt in range(1, 3):
            payload = {
                "model": settings.LLM_MODEL,
                "temperature": temperature,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": user_content + validation_feedback,
                    },
                ],
            }
            started_at = time.perf_counter()
            try:
                async with httpx.AsyncClient(timeout=settings.LLM_TIMEOUT_SECONDS) as client:
                    response = await client.post(url, headers=headers, json=payload)
                    response.raise_for_status()
            except httpx.HTTPStatusError as error:
                status_code = error.response.status_code
                logger.warning(
                    "LLM request failed: agent=%s attempt=%d error_type=%s status_code=%d",
                    agent_name,
                    attempt,
                    type(error).__name__,
                    status_code,
                )
                raise LLMRequestError(
                    f"LLM request for {agent_name} failed (HTTP {status_code})."
                ) from error
            except httpx.HTTPError as error:
                logger.warning(
                    "LLM request failed: agent=%s attempt=%d error_type=%s",
                    agent_name,
                    attempt,
                    type(error).__name__,
                )
                raise LLMRequestError(
                    f"LLM request for {agent_name} failed ({type(error).__name__})."
                ) from error

            elapsed_ms = (time.perf_counter() - started_at) * 1000
            try:
                response_data = response.json()
            except json.JSONDecodeError as error:
                logger.warning(
                    "LLM endpoint returned invalid JSON: agent=%s attempt=%d elapsed_ms=%.1f",
                    agent_name,
                    attempt,
                    elapsed_ms,
                )
                raise LLMRequestError(
                    f"LLM endpoint returned invalid JSON for {agent_name}."
                ) from error
            content = ""
            try:
                content = response_data["choices"][0]["message"]["content"]
                result = response_model.model_validate_json(content)
            except (KeyError, IndexError, TypeError, ValidationError, json.JSONDecodeError) as error:
                logger.warning(
                    "LLM returned invalid structured output: agent=%s attempt=%d elapsed_ms=%.1f",
                    agent_name,
                    attempt,
                    elapsed_ms,
                )
                if attempt == 2:
                    raise LLMOutputError(
                        f"LLM returned invalid structured output for {agent_name} after one retry."
                    ) from error
                validation_feedback = (
                    "\n\nYour previous response was invalid: "
                    + repr(content)[:3000]
                    + "\nValidation error: "
                    + str(error)[:1000]
                    + "\nReturn only valid JSON with all required fields."
                )
                continue

            usage = response_data.get("usage") or {}
            logger.info(
                "LLM call complete: agent=%s attempt=%d elapsed_ms=%.1f prompt_tokens=%s completion_tokens=%s",
                agent_name,
                attempt,
                elapsed_ms,
                usage.get("prompt_tokens", "unknown"),
                usage.get("completion_tokens", "unknown"),
            )
            return result

        raise LLMOutputError(f"LLM returned invalid structured output for {agent_name}.")
