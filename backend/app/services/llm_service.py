
import json
import logging
import re
from typing import Callable

import httpx

from app.core.config import settings


logger = logging.getLogger(__name__)


class LLMService:

    def __init__(self):

        self.provider = settings.llm_provider.lower()

        # Sarvam - Primary
        self.sarvam_api_key = settings.sarvam_api_key
        self.sarvam_model = settings.sarvam_model
        self.sarvam_url = (
            "https://api.sarvam.ai/v2/chat/completions"
        )

        # Groq - Secondary
        self.groq_api_key = settings.groq_api_key
        self.groq_model = settings.groq_model

        # Ollama - Final fallback
        self.ollama_model = settings.ollama_model
        self.ollama_url = settings.ollama_base_url.rstrip("/")

        self.priority = ["sarvam", "groq", "ollama"]

        if self.provider not in self.priority:
            raise ValueError(
                f"Unsupported LLM provider: {self.provider}"
            )

    # --------------------------------------------------
    # PROVIDER ORDER
    # --------------------------------------------------

    def _get_provider_order(self):

        return (
            [self.provider]
            + [
                provider
                for provider in self.priority
                if provider != self.provider
            ]
        )

    # --------------------------------------------------
    # COMMON FALLBACK HANDLER
    # --------------------------------------------------

    def _run_with_fallback(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        validator: Callable | None = None
    ):

        providers = {
            "sarvam": self._generate_sarvam,
            "groq": self._generate_groq,
            "ollama": self._generate_ollama
        }

        last_error = None

        for provider_name in self._get_provider_order():

            try:

                if (
                    provider_name == "sarvam"
                    and not self.sarvam_api_key
                ):
                    raise ValueError(
                        "Sarvam API key is missing."
                    )

                if (
                    provider_name == "groq"
                    and not self.groq_api_key
                ):
                    raise ValueError(
                        "Groq API key is missing."
                    )

                logger.info(
                    "Using LLM provider: %s",
                    provider_name
                )

                response = providers[provider_name](
                    system_prompt,
                    user_prompt,
                    temperature
                )

                # Validate response before accepting it.
                if validator is not None:
                    return validator(response)

                if not response.strip():
                    raise ValueError(
                        "Provider returned an empty response."
                    )

                return response

            except Exception as error:

                last_error = error

                logger.warning(
                    "%s failed: %s",
                    provider_name.upper(),
                    error
                )

                if provider_name != "ollama":
                    logger.warning(
                        "Falling back to the next provider."
                    )

        raise RuntimeError(
            "All LLM providers failed."
        ) from last_error

    # --------------------------------------------------
    # GENERATE TEXT
    # --------------------------------------------------

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.3
    ) -> str:

        return self._run_with_fallback(
            system_prompt,
            user_prompt,
            temperature
        )

    # --------------------------------------------------
    # SARVAM
    # --------------------------------------------------

    def _generate_sarvam(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float
    ) -> str:

        headers = {
            "api-subscription-key": self.sarvam_api_key,
            "Content-Type": "application/json"
        }

        payload = {
            "model": self.sarvam_model,
            "messages": [
                {
                    "role": "system",
                    "content": system_prompt
                },
                {
                    "role": "user",
                    "content": user_prompt
                }
            ],
            "temperature": temperature,
            "max_tokens": 1024
        }

        response = httpx.post(
            self.sarvam_url,
            headers=headers,
            json=payload,
            timeout=90.0
        )

        response.raise_for_status()

        result = response.json()

        content = (
            result.get("choices", [{}])[0]
            .get("message", {})
            .get("content")
        )

        if not isinstance(content, str) or not content.strip():
            raise ValueError(
                "Sarvam returned an empty response."
            )

        return content

    # --------------------------------------------------
    # GROQ
    # --------------------------------------------------

    def _generate_groq(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float
    ) -> str:

        from groq import Groq

        client = Groq(
            api_key=self.groq_api_key,
            timeout=60.0,
            max_retries=0
        )

        response = client.chat.completions.create(
            model=self.groq_model,
            messages=[
                {
                    "role": "system",
                    "content": system_prompt
                },
                {
                    "role": "user",
                    "content": user_prompt
                }
            ],
            temperature=temperature,
            max_tokens=1024
        )

        content = response.choices[0].message.content

        if not content or not content.strip():
            raise ValueError(
                "Groq returned an empty response."
            )

        return content

    # --------------------------------------------------
    # OLLAMA
    # --------------------------------------------------

    def _generate_ollama(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float
    ) -> str:

        payload = {
            "model": self.ollama_model,
            "messages": [
                {
                    "role": "system",
                    "content": system_prompt
                },
                {
                    "role": "user",
                    "content": user_prompt
                }
            ],
            "stream": False,
            "options": {
                "temperature": temperature
            }
        }

        response = httpx.post(
            f"{self.ollama_url}/api/chat",
            json=payload,
            timeout=120.0
        )

        response.raise_for_status()

        result = response.json()

        content = result.get(
            "message", {}
        ).get("content")

        if not isinstance(content, str) or not content.strip():
            raise ValueError(
                "Ollama returned an empty response."
            )

        return content

    # --------------------------------------------------
    # GENERATE JSON WITH FALLBACK VALIDATION
    # --------------------------------------------------

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2
    ) -> dict:

        system_prompt += """

IMPORTANT:
Return ONLY a valid JSON object.
Do not include Markdown code fences.
Do not include explanations outside JSON.
Follow the requested output structure exactly.
"""

        return self._run_with_fallback(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=temperature,
            validator=self._parse_json
        )

    # --------------------------------------------------
    # JSON PARSER
    # --------------------------------------------------

    @staticmethod
    def _parse_json(response: str) -> dict:

        response = response.strip()

        response = re.sub(
            r"^\s*```(?:json)?\s*",
            "",
            response,
            flags=re.IGNORECASE
        )

        response = re.sub(
            r"\s*```\s*$",
            "",
            response
        )

        try:
            result = json.loads(response)

        except json.JSONDecodeError:

            match = re.search(
                r"\{.*\}",
                response,
                re.DOTALL
            )

            if not match:
                raise ValueError(
                    "LLM returned invalid JSON."
                )

            result = json.loads(match.group(0))

        if not isinstance(result, dict):
            raise ValueError(
                "LLM response must be a JSON object."
            )

        return result


# GLOBAL SERVICE INSTANCE
llm_service = LLMService()
