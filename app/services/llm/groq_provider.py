import asyncio
import logging
import time
from typing import Any, Dict, List, Optional
import httpx
import groq
from groq import AsyncGroq
from app.core.config import get_settings
from app.services.llm.provider import (
    BaseLLMProvider,
    LLMAuthenticationError,
    LLMError,
    LLMMessage,
    LLMRateLimitError,
    LLMResponse,
    LLMResponseError,
    LLMTimeoutError,
)

logger = logging.getLogger("support_coach.llm.groq")


class GroqProvider(BaseLLMProvider):
    """Async Groq API provider implementing BaseLLMProvider."""

    provider_name = "groq"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout: Optional[float] = None,
        max_retries: Optional[int] = None,
        default_temperature: Optional[float] = None,
        default_max_tokens: Optional[int] = None,
        client: Optional[AsyncGroq] = None,
    ):
        settings = get_settings()
        self.model = model or settings.LLM_MODEL
        self.timeout = timeout if timeout is not None else settings.LLM_TIMEOUT_SECONDS
        self.max_retries = max_retries if max_retries is not None else settings.LLM_MAX_RETRIES
        self.default_temperature = (
            default_temperature if default_temperature is not None else settings.LLM_TEMPERATURE
        )
        self.default_max_tokens = (
            default_max_tokens if default_max_tokens is not None else settings.LLM_MAX_TOKENS
        )

        if client is not None:
            self.client = client
        else:
            resolved_key = api_key if api_key is not None else settings.get_llm_api_key()
            if not resolved_key or not resolved_key.strip():
                logger.error("GroqProvider initialization failed: API key is missing.")
                raise LLMAuthenticationError(
                    "Groq API key is missing. Set LLM_API_KEY or GROQ_API_KEY in environment."
                )
            self.client = AsyncGroq(
                api_key=resolved_key.strip(),
                timeout=self.timeout,
                max_retries=self.max_retries,
            )

        logger.info(
            "GroqProvider initialized (model=%s, timeout=%.1fs, max_retries=%d)",
            self.model,
            self.timeout,
            self.max_retries,
        )

    async def generate(
        self,
        messages: List[LLMMessage],
        *,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        """Sends an async chat completion request to Groq."""
        if not messages:
            raise ValueError("messages must contain at least one LLMMessage.")

        target_model = model or self.model
        target_temp = temperature if temperature is not None else self.default_temperature
        target_max_tokens = max_tokens if max_tokens is not None else self.default_max_tokens

        payload_messages: List[Dict[str, str]] = [
            {"role": msg.role, "content": msg.content} for msg in messages
        ]
        request_kwargs: Dict[str, Any] = {
            "model": target_model,
            "messages": payload_messages,
            "temperature": target_temp,
            "max_tokens": target_max_tokens,
        }
        if json_mode:
            request_kwargs["response_format"] = {"type": "json_object"}

        started = time.perf_counter()
        logger.debug(
            "Dispatching Groq completion request (model=%s, messages=%d, json_mode=%s)",
            target_model,
            len(payload_messages),
            json_mode,
        )

        try:
            completion = await asyncio.wait_for(
                self.client.chat.completions.create(**request_kwargs),
                timeout=self.timeout,
            )
        except (groq.AuthenticationError, groq.PermissionDeniedError) as exc:
            logger.error("Groq authentication error for model=%s", target_model)
            raise LLMAuthenticationError("Invalid Groq API key or insufficient permissions.") from exc
        except groq.RateLimitError as exc:
            logger.warning("Groq rate limit reached for model=%s", target_model)
            raise LLMRateLimitError("Groq API rate limit exceeded. Please retry shortly.") from exc
        except (groq.APITimeoutError, asyncio.TimeoutError, TimeoutError, httpx.TimeoutException) as exc:
            logger.error("Groq request timed out after %.1fs (model=%s)", self.timeout, target_model)
            raise LLMTimeoutError(f"Groq API request timed out after {self.timeout}s.") from exc
        except groq.APIConnectionError as exc:
            logger.error("Groq connection error for model=%s: %s", target_model, type(exc).__name__)
            raise LLMError("Unable to reach Groq API service.") from exc
        except groq.APIStatusError as exc:
            logger.error("Groq API returned HTTP status %s for model=%s", exc.status_code, target_model)
            raise LLMError(f"Groq API error (status {exc.status_code}).") from exc
        except groq.APIError as exc:
            logger.error("Unexpected Groq API error for model=%s: %s", target_model, type(exc).__name__)
            raise LLMError("Groq API request failed.") from exc

        latency_ms = int((time.perf_counter() - started) * 1000)

        choices = getattr(completion, "choices", None)
        if not choices:
            raise LLMResponseError("Groq API returned no completion choices.")

        message_obj = getattr(choices[0], "message", None)
        content = getattr(message_obj, "content", None) if message_obj is not None else None
        if not content or not str(content).strip():
            raise LLMResponseError("Groq API returned empty message content.")

        usage_dict: Optional[Dict[str, int]] = None
        usage_obj = getattr(completion, "usage", None)
        if usage_obj is not None:
            usage_dict = {
                "prompt_tokens": int(getattr(usage_obj, "prompt_tokens", 0) or 0),
                "completion_tokens": int(getattr(usage_obj, "completion_tokens", 0) or 0),
                "total_tokens": int(getattr(usage_obj, "total_tokens", 0) or 0),
            }

        resolved_model = getattr(completion, "model", None) or target_model
        logger.info(
            "Groq completion succeeded (model=%s, latency_ms=%d, total_tokens=%s)",
            resolved_model,
            latency_ms,
            usage_dict["total_tokens"] if usage_dict else "unknown",
        )

        return LLMResponse(
            content=str(content),
            model=resolved_model,
            provider=self.provider_name,
            usage=usage_dict,
        )


def get_llm_provider(provider_name: Optional[str] = None) -> BaseLLMProvider:
    """Factory that resolves the configured LLM provider."""
    settings = get_settings()
    selected = (provider_name or settings.LLM_PROVIDER or "none").strip().lower()

    if selected == "groq":
        return GroqProvider()
    if selected == "none":
        raise LLMAuthenticationError(
            "LLM provider is disabled (LLM_PROVIDER='none'). Set LLM_PROVIDER='groq' and configure API key."
        )
    raise LLMError(f"Unsupported LLM provider: '{selected}'.")
