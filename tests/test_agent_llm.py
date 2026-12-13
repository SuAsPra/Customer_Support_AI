import json

import httpx
import pytest

from app.schemas.agents import TurnAnalysisOutput
from app.services.agents.llm import LLMClient, LLMRequestError


class FakeSettings:
    LLM_PROVIDER = "openai-compatible"
    LLM_API_KEY = "test-key"
    LLM_BASE_URL = "https://llm.example/v1"
    LLM_MODEL = "test-model"
    LLM_TIMEOUT_SECONDS = 5


class FakeResponse:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        return None

    def json(self):
        return {
            "choices": [{"message": {"content": json.dumps(self.content)}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 8},
        }


class FakeAsyncClient:
    def __init__(self, responses, requests):
        self.responses = responses
        self.requests = requests

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        return None

    async def post(self, url, *, headers, json):
        self.requests.append({"url": url, "headers": headers, "payload": json})
        return self.responses.pop(0)


@pytest.mark.asyncio
async def test_llm_client_retries_invalid_schema_output(monkeypatch):
    responses = [
        FakeResponse(
            {
                "intent": "unknown_label",
                "emotion": "frustrated",
                "frustration_level": 6,
                "satisfaction_trend": "declining",
                "confidence": 0.8,
                "reasoning": "Customer is waiting.",
            }
        ),
        FakeResponse(
            {
                "intent": "refund_status",
                "emotion": "frustrated",
                "frustration_level": 6,
                "satisfaction_trend": "declining",
                "confidence": 0.8,
                "reasoning": "Customer is waiting.",
            }
        ),
    ]
    requests = []

    def fake_client_factory(**kwargs):
        return FakeAsyncClient(responses, requests)

    monkeypatch.setattr("app.services.agents.llm.get_settings", lambda: FakeSettings())
    monkeypatch.setattr("app.services.agents.llm.httpx.AsyncClient", fake_client_factory)

    result = await LLMClient().complete_json(
        agent_name="intent_sentiment",
        system_prompt="Return structured sentiment.",
        user_payload={"current_customer_message": "Where is my refund?"},
        response_model=TurnAnalysisOutput,
        temperature=0.1,
    )

    assert result.intent == "refund_status"
    assert len(requests) == 2
    assert "unknown_label" in requests[1]["payload"]["messages"][1]["content"]


@pytest.mark.asyncio
async def test_llm_client_reports_upstream_http_status(monkeypatch):
    requests = []
    response = httpx.Response(
        429,
        request=httpx.Request("POST", "https://llm.example/v1/chat/completions"),
    )

    def fake_client_factory(**kwargs):
        return FakeAsyncClient([response], requests)

    monkeypatch.setattr("app.services.agents.llm.get_settings", lambda: FakeSettings())
    monkeypatch.setattr("app.services.agents.llm.httpx.AsyncClient", fake_client_factory)

    with pytest.raises(LLMRequestError, match="HTTP 429"):
        await LLMClient().complete_json(
            agent_name="intent_sentiment",
            system_prompt="Return structured sentiment.",
            user_payload={"current_customer_message": "Where is my refund?"},
            response_model=TurnAnalysisOutput,
            temperature=0.1,
        )
