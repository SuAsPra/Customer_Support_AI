import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
import groq
import httpx
import pytest
from pydantic import BaseModel
from app.services.llm.groq_provider import GroqProvider
from app.services.llm.prompt_manager import PromptManager
from app.services.llm.provider import (
    LLMAuthenticationError,
    LLMMessage,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)


class SampleSchema(BaseModel):
    answer: str
    score: int


def _make_mock_groq_client(create_side_effect=None, content='{"answer": "ok", "score": 5}'):
    client = MagicMock()
    completions = MagicMock()
    if create_side_effect is not None:
        completions.create = AsyncMock(side_effect=create_side_effect)
    else:
        mock_completion = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            model="openai/gpt-oss-120b",
            usage=SimpleNamespace(prompt_tokens=12, completion_tokens=8, total_tokens=20),
        )
        completions.create = AsyncMock(return_value=mock_completion)
    client.chat = SimpleNamespace(completions=completions)
    return client


@pytest.mark.asyncio
async def test_groq_provider_successful_response():
    mock_client = _make_mock_groq_client(content='{"answer": "hello", "score": 10}')
    provider = GroqProvider(model="openai/gpt-oss-120b", client=mock_client)

    res = await provider.generate(
        [LLMMessage(role="user", content="Say hello")],
        json_mode=True,
    )

    assert res.provider == "groq"
    assert res.model == "openai/gpt-oss-120b"
    assert res.content == '{"answer": "hello", "score": 10}'
    assert res.usage == {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20}
    mock_client.chat.completions.create.assert_awaited_once()
    call_kwargs = mock_client.chat.completions.create.call_args.kwargs
    assert call_kwargs["response_format"] == {"type": "json_object"}


def test_groq_provider_missing_api_key(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "")
    from app.core.config import get_settings
    get_settings.cache_clear()
    try:
        with pytest.raises(LLMAuthenticationError, match="missing"):
            GroqProvider(api_key="")
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_groq_provider_invalid_api_key_and_no_secret_leak(caplog):
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp = httpx.Response(401, request=req)
    auth_err = groq.AuthenticationError("Invalid API key gsk_secret_12345", response=resp, body=None)
    mock_client = _make_mock_groq_client(create_side_effect=auth_err)

    provider = GroqProvider(client=mock_client)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(LLMAuthenticationError) as exc_info:
            await provider.generate([LLMMessage(role="user", content="Hi")])

    assert "gsk_secret_12345" not in str(exc_info.value)
    assert "gsk_secret_12345" not in caplog.text


@pytest.mark.asyncio
async def test_groq_provider_timeout():
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    timeout_err = groq.APITimeoutError(request=req)
    mock_client = _make_mock_groq_client(create_side_effect=timeout_err)

    provider = GroqProvider(timeout=5.0, client=mock_client)
    with pytest.raises(LLMTimeoutError, match="timed out"):
        await provider.generate([LLMMessage(role="user", content="Hi")])


@pytest.mark.asyncio
async def test_groq_provider_asyncio_timeout():
    mock_client = _make_mock_groq_client(create_side_effect=asyncio.TimeoutError())
    provider = GroqProvider(timeout=1.0, client=mock_client)

    with pytest.raises(LLMTimeoutError, match="timed out"):
        await provider.generate([LLMMessage(role="user", content="Hi")])


@pytest.mark.asyncio
async def test_groq_provider_rate_limit():
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp = httpx.Response(429, request=req)
    rate_err = groq.RateLimitError("Rate limit exceeded", response=resp, body=None)
    mock_client = _make_mock_groq_client(create_side_effect=rate_err)

    provider = GroqProvider(client=mock_client)
    with pytest.raises(LLMRateLimitError):
        await provider.generate([LLMMessage(role="user", content="Hi")])


@pytest.mark.asyncio
async def test_generate_structured_malformed_json_raises_error():
    mock_client = _make_mock_groq_client(content="not valid json at all")
    provider = GroqProvider(client=mock_client)

    with pytest.raises(LLMResponseError, match="Failed to produce valid SampleSchema JSON"):
        await provider.generate_structured(
            [LLMMessage(role="user", content="Return JSON")],
            SampleSchema,
            max_repair_retries=1,
        )
    assert mock_client.chat.completions.create.await_count == 2


@pytest.mark.asyncio
async def test_generate_structured_recovers_with_repair_retry():
    bad_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="{bad json"))],
        model="openai/gpt-oss-120b",
        usage=None,
    )
    good_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"answer": "fixed", "score": 9}'))],
        model="openai/gpt-oss-120b",
        usage=None,
    )
    mock_client = _make_mock_groq_client(create_side_effect=[bad_resp, good_resp])
    provider = GroqProvider(client=mock_client)

    result = await provider.generate_structured(
        [LLMMessage(role="user", content="Return JSON")],
        SampleSchema,
        max_repair_retries=1,
    )
    assert result == SampleSchema(answer="fixed", score=9)
    assert mock_client.chat.completions.create.await_count == 2


def test_prompt_manager_renders_customer_simulator():
    pm = PromptManager()
    msgs = pm.render(
        "customer_simulator",
        persona_guidance="Be short and urgent.",
        turn_number=1,
        product_context="ShopNest",
        scenario="Delayed package",
        persona="impatient",
        emotional_progression="frustrated -> relieved",
        conversation_history="No prior messages.",
    )
    assert len(msgs) == 2
    assert msgs[0].role == "system"
    assert "NEVER invent company policies" in msgs[0].content
    assert msgs[1].role == "user"
    assert "ShopNest" in msgs[1].content
