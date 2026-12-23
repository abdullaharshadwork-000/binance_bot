import asyncio
import json

import httpx
import openai
import pytest

from app.agents.llm_advisor import LLMAdvisor
from app.config import Settings
from app.models import SignalSide, StrategySignal


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ('{"adjustment":-0.25,"reason":"weak setup"}', -0.10),
        ('{"adjustment":0.25,"reason":"strong setup"}', 0.0),
        ('{"adjustment":"-Infinity","reason":"invalid"}', 0.0),
    ],
)
def test_advisor_uses_responses_api_and_bounds_adjustments(monkeypatch, output, expected):
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": output}],
                    }
                ]
            },
        )

    original_client = openai.AsyncOpenAI
    fake_http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    monkeypatch.setattr(
        openai, "AsyncOpenAI", lambda **kwargs: original_client(http_client=fake_http, **kwargs)
    )
    settings = Settings(enable_llm_advisor=True, openai_api_key="test-key")
    adjustment, reason = asyncio.run(
        LLMAdvisor(settings).confidence_adjustment(StrategySignal(SignalSide.BUY, 0.75, "test"))
    )

    assert adjustment == expected
    assert reason == ("LLM advisor unavailable: ValueError" if "Infinity" in output else json.loads(output)["reason"])
    assert len(requests) == 1
    assert requests[0].url.path == "/v1/responses"
    assert json.loads(requests[0].content)["store"] is False
    assert fake_http.is_closed
