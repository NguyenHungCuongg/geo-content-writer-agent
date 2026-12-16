"""Test GeminiLLM bằng client giả ở tầng SDK: không gọi mạng, không cần API key."""

import httpx
import pytest
from google.genai import errors, types
from pydantic import BaseModel

from agent import llm as llm_module
from agent.llm import (
    ConfigError,
    GeminiLLM,
    LLMError,
    LLMResponse,
    Message,
    QuotaExhaustedError,
    ToolCall,
    observe_retries,
)
from agent.tools import Tool

ENV = {"GEMINI_API_KEY": "fake-key", "GEMINI_MODEL": "fake-model"}


def api_error(code: int, details: list | None = None) -> errors.APIError:
    error = {"code": code, "message": "lỗi giả", "status": "X", "details": details or []}
    return errors.APIError(code, {"error": error})


def gemini_response(*parts: types.Part) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=list(parts)))],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=12, candidates_token_count=3
        ),
    )


class FakeClient:
    """Trả lần lượt từng phần tử trong `outcomes`; phần tử là exception thì ném ra."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []
        self.models = self

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def make_llm(client: FakeClient, sleeps: list | None = None) -> GeminiLLM:
    return GeminiLLM(env=ENV, client=client, sleep=(sleeps if sleeps is not None else []).append)


@pytest.mark.parametrize("missing", ["GEMINI_API_KEY", "GEMINI_MODEL"])
def test_missing_env_var_gives_one_line_error(missing):
    env = {k: v for k, v in ENV.items() if k != missing}
    with pytest.raises(ConfigError) as exc:
        GeminiLLM(env=env)
    assert missing in str(exc.value)
    assert "\n" not in str(exc.value)


def test_retries_429_with_backoff_then_succeeds():
    client = FakeClient(api_error(429), api_error(429), gemini_response(types.Part(text="ok")))
    sleeps = []
    response = make_llm(client, sleeps).generate([Message.user("chào")])
    assert response.text == "ok"
    assert len(client.calls) == 3
    assert sleeps == [2.0, 4.0]


def test_gives_up_after_three_retries():
    client = FakeClient(*[api_error(429)] * 4)
    sleeps = []
    with pytest.raises(LLMError, match="3 lần thử lại"):
        make_llm(client, sleeps).generate([Message.user("chào")])
    assert len(client.calls) == 4
    assert sleeps == [2.0, 4.0, 8.0]


@pytest.mark.parametrize("code", [500, 503, 504])
def test_retries_transient_server_errors(code):
    client = FakeClient(api_error(code), gemini_response(types.Part(text="ok")))
    assert make_llm(client).generate([Message.user("chào")]).text == "ok"


def test_retries_503_waits_longer_for_demand_spike():
    client = FakeClient(api_error(503), gemini_response(types.Part(text="ok")))
    sleeps = []
    make_llm(client, sleeps).generate([Message.user("chào")])
    assert sleeps == [5.0]


def test_env_custom_retries_and_backoff():
    custom_env = {**ENV, "GEMINI_MAX_RETRIES": "5", "GEMINI_BACKOFF_S": "3.0"}
    llm = GeminiLLM(env=custom_env, client=FakeClient())
    assert llm.max_retries == 5
    assert llm.backoff_s == 3.0


def test_waits_retry_delay_given_by_gemini():
    retry_info = {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "37s"}
    client = FakeClient(api_error(429, [retry_info]), gemini_response(types.Part(text="ok")))
    sleeps = []
    make_llm(client, sleeps).generate([Message.user("chào")])
    assert sleeps == [37.0]


def test_fails_fast_on_daily_quota_429_without_sleeping():
    retry_info = {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "81304s"}
    client = FakeClient(api_error(429, [retry_info]))
    sleeps = []
    with pytest.raises(LLMError, match="quota dài hạn"):
        make_llm(client, sleeps).generate([Message.user("chào")])
    assert len(client.calls) == 1
    assert sleeps == []


def test_fails_fast_on_per_day_quota_message_without_retry_info():
    err = errors.APIError(
        429,
        {
            "error": {
                "code": 429,
                "message": "Generate content requests per day limit exceeded on Free Tier.",
                "status": "RESOURCE_EXHAUSTED",
                "details": [],
            }
        },
    )
    client = FakeClient(err)
    sleeps = []
    with pytest.raises(LLMError, match="quota dài hạn"):
        make_llm(client, sleeps).generate([Message.user("chào")])
    assert len(client.calls) == 1
    assert sleeps == []


def test_retries_per_minute_free_tier_429_normally():
    retry_info = {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "42s"}
    err = errors.APIError(
        429,
        {
            "error": {
                "code": 429,
                "message": (
                    "Quota exceeded for metric: generate_content_free_tier_requests, limit: 15, "
                    "description: Generate content requests per minute limit exceeded on Free Tier."
                ),
                "status": "RESOURCE_EXHAUSTED",
                "details": [retry_info],
            }
        },
    )
    client = FakeClient(err, gemini_response(types.Part(text="ok")))
    sleeps = []
    assert make_llm(client, sleeps).generate([Message.user("chào")]).text == "ok"
    assert len(client.calls) == 2
    assert sleeps == [42.0]


def test_fails_fast_on_quota_failure_details_without_retry_info():
    quota_failure = {
        "@type": "type.googleapis.com/google.rpc.QuotaFailure",
        "violations": [
            {
                "quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier",
                "quotaValue": "20",
            }
        ],
    }
    client = FakeClient(api_error(429, [quota_failure]))
    sleeps = []
    with pytest.raises(QuotaExhaustedError) as exc:
        make_llm(client, sleeps).generate([Message.user("chào")])
    assert exc.value.reason == "quota_exhausted"
    assert len(client.calls) == 1
    assert sleeps == []


def test_fails_fast_on_zero_quota_limit_violation():
    quota_failure = {
        "@type": "type.googleapis.com/google.rpc.QuotaFailure",
        "violations": [{"quotaId": "GenerateContentInputTokens", "quotaValue": "0"}],
    }
    client = FakeClient(api_error(429, [quota_failure]))
    sleeps = []
    with pytest.raises(QuotaExhaustedError):
        make_llm(client, sleeps).generate([Message.user("chào")])
    assert len(client.calls) == 1
    assert sleeps == []


def test_handles_unwrapped_and_nullable_api_error_details():
    unwrapped = errors.APIError(
        429,
        {
            "details": [
                {
                    "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                    "violations": [{"quotaId": "requests_per_day", "quotaValue": "50"}],
                }
            ]
        },
    )
    nullable = errors.APIError(429, {"error": None, "details": None})
    sleeps: list[float] = []
    with pytest.raises(QuotaExhaustedError):
        make_llm(FakeClient(unwrapped), sleeps).generate([Message.user("chào")])
    assert sleeps == []

    # Nullable payload must not crash with AttributeError; retries cleanly then succeeds
    res = make_llm(
        FakeClient(nullable, gemini_response(types.Part(text="ok"))), sleeps
    ).generate([Message.user("chào")])
    assert res.text == "ok"


def test_exhausted_429_retries_raise_quota_exhausted_error():
    client = FakeClient(*[api_error(429)] * 4)
    sleeps = []
    with pytest.raises(QuotaExhaustedError, match="3 lần thử lại") as exc:
        make_llm(client, sleeps).generate([Message.user("chào")])
    assert exc.value.reason == "quota_exhausted"


def test_stops_when_total_retry_wait_budget_exceeded():
    retry_info = {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "90s"}
    client = FakeClient(*[api_error(429, [retry_info])] * 4)
    sleeps = []
    llm = GeminiLLM(
        env=ENV,
        client=client,
        max_retries=3,
        max_total_retry_wait_s=120.0,
        sleep=sleeps.append,
    )
    with pytest.raises(QuotaExhaustedError, match="ngân sách chờ"):
        llm.generate([Message.user("chào")])
    assert sleeps == [90.0]
    assert len(client.calls) == 2


def test_emits_retry_event_via_observer_before_sleeping():
    retry_info = {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "12s"}
    client = FakeClient(api_error(429, [retry_info]), gemini_response(types.Part(text="ok")))
    seen = []
    sleeps = []
    with observe_retries(seen.append):
        assert make_llm(client, sleeps).generate([Message.user("chào")]).text == "ok"
    assert sleeps == [12.0]
    assert len(seen) == 1
    assert seen[0]["source"] == "llm"
    assert seen[0]["code"] == 429
    assert seen[0]["attempt"] == 1
    assert seen[0]["max_retries"] == 3
    assert seen[0]["wait_s"] == 12.0


def test_retries_network_error_then_succeeds():
    client = FakeClient(httpx.ConnectError("mất mạng"), gemini_response(types.Part(text="ok")))
    assert make_llm(client).generate([Message.user("chào")]).text == "ok"


def test_network_error_after_retries_becomes_llm_error():
    client = FakeClient(*[httpx.ReadTimeout("quá thời gian")] * 4)
    with pytest.raises(LLMError, match="mạng"):
        make_llm(client).generate([Message.user("chào")])


def test_real_client_has_timeout(monkeypatch):
    created = {}
    monkeypatch.setattr(llm_module.genai, "Client", lambda **kw: created.update(kw))
    GeminiLLM(env=ENV)
    assert created["http_options"].timeout > 0
    assert created["http_options"].httpx_client is not None


def test_real_client_allows_disabling_force_ipv4(monkeypatch):
    created = {}
    monkeypatch.setattr(llm_module.genai, "Client", lambda **kw: created.update(kw))
    GeminiLLM(env={**ENV, "GEMINI_FORCE_IPV4": "0"})
    assert created["http_options"].httpx_client is None


def test_does_not_retry_bad_request():
    client = FakeClient(api_error(400))
    with pytest.raises(LLMError, match="400"):
        make_llm(client).generate([Message.user("chào")])
    assert len(client.calls) == 1


def test_parses_tool_calls_and_token_usage():
    call = types.FunctionCall(id="c1", name="load_brand_kit", args={"path": "brand_kit.yaml"})
    response = make_llm(FakeClient(gemini_response(types.Part(function_call=call)))).generate(
        [Message.user("đọc brand kit")]
    )
    assert response.tool_calls == [ToolCall("c1", "load_brand_kit", {"path": "brand_kit.yaml"})]
    assert response.text is None
    assert (response.input_tokens, response.output_tokens) == (12, 3)
    assert response.raw is not None


def test_keeps_missing_tool_call_id_as_none():
    call = types.FunctionCall(name="load_brand_kit", args={})
    response = make_llm(FakeClient(gemini_response(types.Part(function_call=call)))).generate(
        [Message.user("đọc brand kit")]
    )
    assert response.tool_calls[0].id is None


def test_empty_model_turn_is_not_sent_back():
    blocked = types.GenerateContentResponse(candidates=[types.Candidate(
        content=types.Content(role="model", parts=None), finish_reason="SAFETY"
    )])
    client = FakeClient(blocked, gemini_response(types.Part(text="ok")))
    llm = make_llm(client)
    empty = llm.generate([Message.user("chào")])
    llm.generate([Message.user("chào"), Message.model(empty), Message.user("sửa lại")])

    assert [c.role for c in client.calls[1]["contents"]] == ["user", "user"]


def test_rebuilt_empty_model_turn_is_not_sent_back():
    client = FakeClient(gemini_response(types.Part(text="ok")))
    make_llm(client).generate([Message.user("a"), Message.model(LLMResponse()), Message.user("b")])
    assert [c.role for c in client.calls[0]["contents"]] == ["user", "user"]


class Answer(BaseModel):
    value: int


class PathArgs(BaseModel):
    path: str


def test_sends_schema_tools_and_tool_results():
    tool = Tool("load_brand_kit", "Đọc brand kit", PathArgs, lambda a: {})
    call = ToolCall("c1", "load_brand_kit", {"path": "brand_kit.yaml"})
    history = [
        Message.user("đọc brand kit"),
        Message(role="model", tool_calls=[call]),
        Message.tool(call, {"ok": True}),
    ]
    client = FakeClient(gemini_response(types.Part(text='{"value": 1}')))
    make_llm(client).generate(history, system="Bạn là agent", tools=[tool], schema=Answer)

    sent = client.calls[0]
    config = sent["config"]
    assert sent["model"] == "fake-model"
    assert config.system_instruction == "Bạn là agent"
    assert config.response_json_schema == Answer.model_json_schema()
    assert config.tools[0].function_declarations[0].name == "load_brand_kit"

    roles = [c.role for c in sent["contents"]]
    assert roles == ["user", "model", "user"]
    assert sent["contents"][2].parts[0].function_response.response == {"ok": True}
