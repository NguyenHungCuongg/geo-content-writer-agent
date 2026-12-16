# Quota & Stall Detection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Detect API quota exhaustion and long silent stalls end-to-end (LLM, embedding tools, agent loop, SSE stream, and React UI) so the application fails fast on unrecoverable quota errors and pushes live retry/stall warnings to the user instead of hanging silently inside loops.

**Architecture:** Introduce a `QuotaExhaustedError(LLMError)` subclass (`reason="quota_exhausted"`) and a `ContextVar`-based retry observer in `agent/llm.py` so every LLM and embedding call can emit `decision` (`action="llm_retry"`) trace events before sleeping, enforce a total retry wait budget, and abort loops immediately when quota is exhausted. On the transport/UI layer, add a synthetic SSE stall watchdog in `app/backend/main.py` (`action="stall_warning"`, not persisted to JSONL traces) and a matching live warning banner + quota error title + client-side silence fallback in the React frontend.

**Tech Stack:** Python 3.12+ (`google-genai`, `httpx`, `pydantic`, `FastAPI`, `pytest`, `ruff`), TypeScript / React 19 / Vite 8 / Node 24 (`node --test`, `oxlint`).

**Spec:** Derived from codebase audit and user requirements in this session (2026-12-16): detect API quota exhaustion and runtime stalls, push immediate notifications out to the user instead of stalling silently in agent/retry loops.

## Global Constraints

- **No new external dependencies:** Use Python stdlib (`contextvars`, `time`, `asyncio`) and existing dependencies (`google-genai`, `FastAPI`, `React`).
- **Backwards-compatible trace schema:** Keep `agent/trace.py` `EVENTS` unchanged (`{"input", "llm_call", "tool_call", "skill_invocation", "error", "decision", "output", "node"}`). Emit retry and stall notices as `event="decision"` with `action="llm_retry"` / `action="stall_warning"`. Synthetic SSE `stall_warning` events must NOT be written to `traces/<run_id>.jsonl`.
- **Backwards-compatible LLM protocol & exception hierarchy:** `QuotaExhaustedError` MUST inherit from `LLMError` so existing `except LLMError:` blocks continue to work; `LLM.generate()` signature stays unchanged.
- **CODEOWNERS / D-16 awareness:** `agent/kb.py` is owned by `@senkochi`; `agent/loop.py` and `agent/graph.py` are owned by `@NguyenHungCuongg`; `agent/llm.py`, `agent/tools/__init__.py`, `agent/tools/dedupe.py`, and `app/` are shared. Request `@senkochi` review if `agent/kb.py` is touched in the same PR.
- **Verification & git rules:** `.venv/Scripts/ruff.exe check .`, `.venv/Scripts/pytest.exe`, `node --test app/frontend/src/lib/navigation.test.ts`, and `npm run build` (in `app/frontend`) must all pass. Never run `git push` or create/merge PRs without explicit user approval.

## Review Focus

1. **429 `QuotaFailure` in `details` (`quotaValue: "0"` or `PerDay` in `quotaId`) without `RetryInfo` and without `"per day"` in `message`:** Must fail fast with `QuotaExhaustedError` (0 retries, 0 sleep) — pinned in Task 1 (`test_fails_fast_on_quota_failure_details_without_retry_info`).
2. **Repeated per-minute 429s whose cumulative `retryDelay` exceeds `MAX_TOTAL_RETRY_WAIT_S` (180s):** Must stop before sleeping past the budget and raise `QuotaExhaustedError` instead of silently sleeping ~5 minutes — pinned in Task 1 (`test_stops_when_total_retry_wait_budget_exceeded`).
3. **Quota exhaustion inside a tool (`kb_search`, `kb_ingest`, `dedupe_prompts`) or inside `AgentRun.compact()`:** Must NOT be swallowed as `ToolResult(ok=False)` or `compaction_failed`; must record the failed `tool_call` (if from a tool) and terminate `run_agent` immediately with `error` (`reason="quota_exhausted"`) — pinned in Task 2 (`test_tool_quota_exhausted_stops_agent_loop_immediately`, `test_compact_quota_exhausted_stops_run_immediately`).
4. **SSE replay (`live=False`) vs live stream recovering after silence:** Replay must NEVER emit `stall_warning`; live streams must emit `stall_warning` after `stall_warn_s` of silence and reset the timer as soon as a real event arrives — pinned in Task 3 (`test_follow_emits_stall_warning_while_live_and_resets_on_new_event`, `test_follow_never_emits_stall_warning_on_replay`).
5. **Frontend live warning banner sticking after recovery or run end:** `getActiveRuntimeWarning()` must clear immediately when a progress event (`llm_call`, `tool_call`, `node`, `output`, `error`) follows `llm_retry`/`stall_warning` or when `runStatus !== 'running'` — pinned in Task 4 (`getActiveRuntimeWarning` test in `app/frontend/src/lib/navigation.test.ts`).

---

## File Structure

| File | Responsibility |
|---|---|
| `agent/llm.py` | `LLMError.reason`, `QuotaExhaustedError`, expanded `is_long_quota_exhausted()`, `observe_retries()` / `emit_retry_event()`, retry wait budget (`MAX_TOTAL_RETRY_WAIT_S`), retry notification in `GeminiLLM.call_with_retry()`. |
| `agent/tools/__init__.py` | `is_transient()` rejects `QuotaExhaustedError` and long-quota 429; `Tool.run()` re-raises `QuotaExhaustedError`; `Tool.call()` propagates `contextvars` to worker thread. |
| `agent/tools/dedupe.py` | `gemini_embed()` converts long-quota 429 `APIError` into `QuotaExhaustedError`. |
| `agent/kb.py` | `PgKB._default_gemini_embed()` converts quota 429 into `QuotaExhaustedError`, emits retry events, caps per-call retry budget below tool timeout so 429 is never masked as `TimeoutError`. |
| `agent/loop.py` | `run_agent()` attaches `observe_retries` to `tracer`, logs `e.reason` on `LLMError`; `run_tool()` logs failed `tool_call` before re-raising `QuotaExhaustedError`; `compact()` re-raises `QuotaExhaustedError`. |
| `agent/graph.py` | Nodes `research`, `write`, `fact_check` log `reason=e.reason` when catching `LLMError`. |
| `app/backend/main.py` | SSE `follow()` stall watchdog (`SSE_STALL_WARN_S`, `SSE_STALL_REPEAT_S`) yielding synthetic non-persisted `stall_warning` events while live. |
| `app/frontend/src/lib/events.ts` | `describeEventMeta()` for `llm_retry` and `stall_warning`; pure `getActiveRuntimeWarning()` selector. |
| `app/frontend/src/api.ts` | Optional client-side silence watchdog (`stallTimeoutMs`, `onStall`) on `watchRun()`. |
| `app/frontend/src/state/workspaceContext.ts` & `WorkspaceProvider.tsx` | `stallNotice` stream field wired to `watchRun`'s `onStall` fallback and cleared on any event or reset. |
| `app/frontend/src/components/RunProgressRail.tsx` | `quota_exhausted` error title and live warning banner (`alert--warning`) for active retry/stall warnings. |

---

### Task 1: Quota Classification, Retry Budget & Retry Observer (`agent/llm.py`)

**Files:**
- Modify: `agent/llm.py:22-35`, `agent/llm.py:153-258`
- Test: `tests/test_llm.py`

**Interfaces:**
- Consumes: `agent.tools.RETRYABLE_CODES`
- Produces:
  - `MAX_TOTAL_RETRY_WAIT_S: float = 180.0` (override via env `GEMINI_MAX_RETRY_WAIT_S`)
  - `class LLMError(Exception)` with attribute `reason: str = "llm_error"`
  - `class QuotaExhaustedError(LLMError)` with `reason: str = "quota_exhausted"` and `retry_after_s: float | None = None`
  - `observe_retries(callback: Callable[[dict[str, Any]], None]) -> AbstractContextManager[None]`
  - `emit_retry_event(*, source: str, code: int | None, attempt: int, max_retries: int, wait_s: float, message: str) -> None`
  - `is_long_quota_exhausted(error: errors.APIError, delay: float) -> bool` (inspects `delay > MAX_RETRY_DELAY_S`, `QuotaFailure` violations, and message markers)
  - `GeminiLLM.__init__(..., max_total_retry_wait_s: float | None = None, on_retry: Callable[[dict[str, Any]], None] | None = None)`

- [ ] **Step 1: Write failing tests in `tests/test_llm.py`**

Add tests covering `QuotaExhaustedError`, `QuotaFailure` details inspection, retry wait budget, retry exhaustion on 429, and `observe_retries` / `on_retry` callbacks:

```python
from agent.llm import QuotaExhaustedError, observe_retries

def test_fails_fast_on_quota_failure_details_without_retry_info():
    quota_failure = {
        "@type": "type.googleapis.com/google.rpc.QuotaFailure",
        "violations": [
            {"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "quotaValue": "20"}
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/pytest.exe tests/test_llm.py -v`
Expected: FAIL (`ImportError: cannot import name 'QuotaExhaustedError'`).

- [ ] **Step 3: Implement quota classification, retry budget, and retry observer in `agent/llm.py`**

Implement in `agent/llm.py`:
- Constant `MAX_TOTAL_RETRY_WAIT_S = 180.0`.
- `LLMError`: set `reason: str = "llm_error"` (accept optional `reason: str | None = None` in `__init__`).
- `QuotaExhaustedError(LLMError)`: default `reason = "quota_exhausted"`, store `retry_after_s: float | None = None`.
- `_RETRY_OBSERVER: contextvars.ContextVar[Callable[[dict[str, Any]], None] | None] = contextvars.ContextVar("retry_observer", default=None)`, `@contextmanager def observe_retries(callback)` resetting token in `finally`, and `emit_retry_event(...)` forwarding payload to active observer (silently ignoring observer exceptions so logging never breaks retries).
- Expand `is_long_quota_exhausted(error: errors.APIError, delay: float) -> bool`:
  - Return `False` if `error.code != 429`.
  - Return `True` if `delay > MAX_RETRY_DELAY_S`.
  - Inspect `error.details.get("error", {}).get("details", [])` for `@type` ending with `"QuotaFailure"`: return `True` if any violation has `"perday"` / `"daily"` in `str(v.get("quotaId", "")).lower()` or `str(v.get("quotaValue", "")).strip() == "0"`.
  - Inspect `(error.message or "").lower()` for `"per day"`, `"daily limit"`, `"limit: 0"`, or `"billing"`.
- Update `GeminiLLM.__init__`: add `max_total_retry_wait_s: float | None = None` (default from `GEMINI_MAX_RETRY_WAIT_S` or `MAX_TOTAL_RETRY_WAIT_S`) and `on_retry: Callable[[dict[str, Any]], None] | None = None`.
- Update `GeminiLLM.call_with_retry()`:
  - Track `waited_s = 0.0` and `last_code: int | None = None`.
  - On `is_long_quota_exhausted(e, delay)`: raise `QuotaExhaustedError(f"Gemini hết quota dài hạn (không thử lại): {failure}", retry_after_s=delay or None) from e`.
  - Compute `wait_s = max(delay, self.backoff_s * 2**attempt)`.
  - If `attempt == self.max_retries`: raise `QuotaExhaustedError` if `last_code == 429` else `LLMError`.
  - If `waited_s + wait_s > self.max_total_retry_wait_s`: raise `QuotaExhaustedError` (if `last_code == 429`) or `LLMError` with message containing `"ngân sách chờ"`.
  - Before `self.sleep(wait_s)`: emit retry event via `self.on_retry` (if set) and `emit_retry_event(source="llm", code=last_code, attempt=attempt + 1, max_retries=self.max_retries, wait_s=round(wait_s, 1), message=failure)`, then `waited_s += wait_s` and `self.sleep(wait_s)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/pytest.exe tests/test_llm.py -v`
Expected: PASS (all existing + 5 new tests pass).

- [ ] **Step 5: Commit**

```bash
git add agent/llm.py tests/test_llm.py
git commit -m "feat(llm): detect quota exhaustion, bound retry wait, and emit retry events"
```

---

### Task 2: Propagate Quota Exhaustion & Retry Events Through Tools, Embeddings & Agent Loop

**Files:**
- Modify: `agent/tools/__init__.py:15-81`
- Modify: `agent/tools/dedupe.py:74-84`
- Modify: `agent/kb.py:400-436`
- Modify: `agent/loop.py:118-139`, `agent/loop.py:200-248`
- Modify: `agent/graph.py:513-523`, `agent/graph.py:599-609`, `agent/graph.py:677-687`
- Test: `tests/test_tools.py`, `tests/test_kb.py`, `tests/test_loop.py`

**Interfaces:**
- Consumes: `QuotaExhaustedError`, `LLMError.reason`, `is_long_quota_exhausted`, `retry_delay`, `observe_retries`, `emit_retry_event` from `agent/llm.py`
- Produces:
  - `Tool.run()` re-raises `QuotaExhaustedError` directly (never wraps into `ToolResult(ok=False)`).
  - `run_agent()` logs `decision` (`action="llm_retry"`) whenever `emit_retry_event` fires during the run, and logs `error` with `reason="quota_exhausted"` (when `QuotaExhaustedError`) or `reason="llm_error"` (other `LLMError`).
  - `PgKB._default_gemini_embed()` caps retries to `max_retries=2` with sleep capped to `4.0s` (total <= 8s, well below `kb_search` `15s` timeout) and raises `QuotaExhaustedError` on quota exhaustion or exhausted 429 retries.

- [ ] **Step 1: Write failing tests in `tests/test_tools.py`, `tests/test_kb.py`, and `tests/test_loop.py`**

In `tests/test_tools.py`:
```python
from agent.llm import QuotaExhaustedError

def test_tool_does_not_swallow_or_retry_quota_exhausted():
    tool, attempts = counting_tool([QuotaExhaustedError("hết quota ngày")])
    with pytest.raises(QuotaExhaustedError, match="hết quota ngày"):
        tool.run({"value": 10})
    assert attempts == [1]

def test_tool_does_not_retry_daily_quota_429_api_error():
    retry_info = {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "80000s"}
    tool, attempts = counting_tool([api_error(429, [retry_info])])
    result = tool.run({"value": 10})
    assert result.ok is False
    assert attempts == [1]
```

In `tests/test_kb.py`:
```python
import pytest
from google.genai import errors
from agent.llm import QuotaExhaustedError, observe_retries

def test_pgkb_default_embed_fails_fast_on_quota_exhausted(monkeypatch):
    err = errors.APIError(
        429,
        {
            "error": {
                "code": 429,
                "message": "Generate content requests per day limit exceeded.",
                "status": "RESOURCE_EXHAUSTED",
                "details": [],
            }
        },
    )
    calls = []

    class FakeEmbedModels:
        def embed_content(self, **kwargs):
            calls.append(kwargs)
            raise err

    class FakeClient:
        models = FakeEmbedModels()

    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")
    monkeypatch.setattr("agent.llm.make_genai_client", lambda *a, **kw: FakeClient())
    monkeypatch.setattr("agent.kb.time.sleep", lambda _: (_ for _ in ()).throw(AssertionError("should not sleep")))

    with pytest.raises(QuotaExhaustedError):
        PgKB(conn=None)._default_gemini_embed(["sơn chống nóng"])
    assert len(calls) == 1

def test_pgkb_default_embed_emits_retry_and_raises_quota_exhausted_within_tool_timeout(monkeypatch):
    err = errors.APIError(429, {"error": {"code": 429, "message": "rate limit", "status": "RESOURCE_EXHAUSTED", "details": []}})
    class FakeEmbedModels:
        def embed_content(self, **kwargs):
            raise err
    class FakeClient:
        models = FakeEmbedModels()

    sleeps = []
    seen = []
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")
    monkeypatch.setattr("agent.llm.make_genai_client", lambda *a, **kw: FakeClient())
    monkeypatch.setattr("agent.kb.time.sleep", sleeps.append)

    with observe_retries(seen.append):
        with pytest.raises(QuotaExhaustedError):
            PgKB(conn=None)._default_gemini_embed(["sơn chống nóng"])
    assert sum(sleeps) <= 8.0
    assert len(seen) == len(sleeps) and all(e["source"] == "embedding" for e in seen)
```

In `tests/test_loop.py`:
```python
from agent.llm import QuotaExhaustedError, emit_retry_event

def test_tool_quota_exhausted_stops_agent_loop_immediately():
    def quota_fn(args: EchoArgs) -> dict:
        raise QuotaExhaustedError("Gemini embedding hết quota")

    quota_tool = Tool("quota_tool", "Ném QuotaExhaustedError", EchoArgs, quota_fn)
    llm = FakeLLM(tool_call(name="quota_tool", n=1), text('{"value": 1}'))
    tracer = Tracer("test-quota-tool")

    with pytest.raises(QuotaExhaustedError):
        run(llm, tracer, tools=[quota_tool])

    assert len(llm.calls) == 1
    assert any(e["event"] == "tool_call" and e["name"] == "quota_tool" and e["ok"] is False for e in tracer.events)
    assert tracer.events[-1]["event"] == "error"
    assert tracer.events[-1]["reason"] == "quota_exhausted"

def test_compact_quota_exhausted_stops_run_immediately():
    class QuotaOnCompactLLM(FakeLLM):
        def generate(self, messages, *, system=None, tools=None, schema=None):
            if schema is not None and schema.__name__ == "Checkpoint":
                raise QuotaExhaustedError("Hết quota khi compact")
            resp = super().generate(messages, system=system, tools=tools, schema=schema)
            resp.input_tokens = 5000
            return resp

    llm = QuotaOnCompactLLM(tool_call(n=1), text('{"value": 1}'))
    tracer = Tracer("test-compact-quota")
    with pytest.raises(QuotaExhaustedError):
        run(llm, tracer, tools=[ECHO], compact_at_tokens=1000)

    assert tracer.events[-1]["event"] == "error"
    assert tracer.events[-1]["reason"] == "quota_exhausted"

def test_run_agent_logs_retry_decisions_from_llm():
    class RetryingLLM(FakeLLM):
        def generate(self, messages, *, system=None, tools=None, schema=None):
            emit_retry_event(source="llm", code=429, attempt=1, max_retries=3, wait_s=5.0, message="lỗi 429")
            return super().generate(messages, system=system, tools=tools, schema=schema)

    tracer = Tracer("test-retry-log")
    result = run(RetryingLLM(text('{"value": 4}')), tracer)
    assert result.output == Answer(value=4)
    retries = [e for e in tracer.events if e["event"] == "decision" and e.get("action") == "llm_retry"]
    assert len(retries) == 1
    assert retries[0]["code"] == 429 and retries[0]["wait_s"] == 5.0
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/pytest.exe tests/test_tools.py tests/test_kb.py tests/test_loop.py -v`
Expected: FAIL on the newly added tests.

- [ ] **Step 3: Implement propagation across `agent/tools/__init__.py`, `agent/tools/dedupe.py`, `agent/kb.py`, `agent/loop.py`, and `agent/graph.py`**

- **`agent/tools/__init__.py`**:
  - Import `contextvars` in stdlib imports. Note circular-import safety: `agent/llm.py` imports `RETRYABLE_CODES` and `Tool` from `agent.tools`, so import `QuotaExhaustedError`, `is_long_quota_exhausted`, `retry_delay` lazily inside `is_transient()` and `Tool.run()` (avoiding top-level circular import).
  - In `is_transient(e)`: return `False` if `isinstance(e, QuotaExhaustedError)`; if `isinstance(e, errors.APIError)` return `e.code in RETRYABLE_CODES and not is_long_quota_exhausted(e, retry_delay(e))`.
  - In `Tool.run()`: add `except QuotaExhaustedError: raise` before `except Exception as e:`.
  - In `Tool.call()`: submit `contextvars.copy_context().run, self.fn, parsed` to `executor.submit(...)`.
- **`agent/tools/dedupe.py`**:
  - In `gemini_embed(texts)`: wrap `client.models.embed_content(...)` in `try/except errors.APIError as e:`; if `is_long_quota_exhausted(e, retry_delay(e))`, raise `QuotaExhaustedError(f"Gemini embedding hết quota dài hạn: {e.message}", retry_after_s=retry_delay(e) or None) from e`; otherwise re-raise `e`.
- **`agent/kb.py`**:
  - In `PgKB._default_gemini_embed()`: import `QuotaExhaustedError`, `emit_retry_event`, `is_long_quota_exhausted`, `make_genai_client`, `retry_delay` from `agent.llm`. Set `max_retries = 2`, `max_embed_wait_s = 4.0`.
  - On `errors.APIError as e`: if `is_long_quota_exhausted(e, delay)` raise `QuotaExhaustedError(...) from e`; if `e.code not in RETRYABLE_CODES and e.code != 429` raise; if `attempt == max_retries`: raise `QuotaExhaustedError(...)` if `e.code == 429` else re-raise; otherwise compute `wait_s = min(max(delay, 2.0 * (2**attempt)), max_embed_wait_s)` (or if `delay > max_embed_wait_s` and `e.code == 429`, raise `QuotaExhaustedError` immediately rather than letting `Tool.call` time out), call `emit_retry_event(source="embedding", code=e.code, attempt=attempt + 1, max_retries=max_retries, wait_s=round(wait_s, 1), message=f"lỗi {e.code}: {e.message}")`, then `time.sleep(wait_s)`.
- **`agent/loop.py`**:
  - Import `QuotaExhaustedError, observe_retries` from `agent.llm`.
  - In `run_agent()`: wrap `run.act(...)` and `run.finalize(...)` inside `with observe_retries(lambda info: run.tracer.log("decision", action="llm_retry", **info)):`.
  - In `run_agent()` `except LLMError as e:`: log `run.tracer.log("error", reason=e.reason, message=str(e))`.
  - In `AgentRun.compact()`: `except QuotaExhaustedError: raise` before `except (LLMError, ValidationError) as e:`.
  - In `AgentRun.run_tool()`: wrap `tool.run(call.args)` in `try/except QuotaExhaustedError as e:` that logs `tool_call` (`ok=False, data=None, error=str(e), duration_ms=...`) and re-raises `e`.
- **`agent/graph.py`**:
  - In `node_research`, `node_write`, `node_fact_check`: replace `reason="llm_error"` with `reason=e.reason` inside `except LLMError as e:`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/pytest.exe tests/test_tools.py tests/test_kb.py tests/test_loop.py tests/test_graph.py tests/test_llm.py -v`
Expected: PASS (no circular import, all existing and new tests green).

- [ ] **Step 5: Commit**

```bash
git add agent/tools/__init__.py agent/tools/dedupe.py agent/kb.py agent/loop.py agent/graph.py tests/test_tools.py tests/test_kb.py tests/test_loop.py
git commit -m "feat(agent): fail fast on quota exhaustion in tools, embeddings, and loop"
```

---

### Task 3: Backend SSE Stall Watchdog (`app/backend/main.py`)

**Files:**
- Modify: `app/backend/main.py:75-80`, `app/backend/main.py:765-785`
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: `tracer.events` list and `ACTIVE_TASKS` in `app/backend/main.py`
- Produces:
  - Constants `SSE_STALL_WARN_S: float` (default `45.0`, from env `SSE_STALL_WARN_S`) and `SSE_STALL_REPEAT_S: float` (default `30.0`, from env `SSE_STALL_REPEAT_S`)
  - Updated `async def follow(events: list[dict], live: bool | Callable[[], bool] = True, *, stall_warn_s: float = SSE_STALL_WARN_S, stall_repeat_s: float = SSE_STALL_REPEAT_S) -> AsyncIterator[dict]`
  - Synthetic SSE event shape (NOT appended to `events` / NOT written to trace JSONL):
    ```json
    {
      "ts": "<ISO-8601 UTC>",
      "run_id": "<run_id or empty>",
      "event": "decision",
      "action": "stall_warning",
      "idle_seconds": 45,
      "message": "Phiên chạy chưa có phản hồi mới sau 45 giây (có thể đang chờ API hoặc giới hạn tốc độ)."
    }
    ```

- [ ] **Step 1: Write failing tests in `tests/test_app.py`**

Add tests for live stall emission, timer reset on new event, non-persistence into `tracer.events`, and replay silence:

```python
def test_follow_emits_stall_warning_while_live_and_resets_on_new_event(tmp_path):
    tracer = Tracer("r-stall", traces_dir=tmp_path)
    tracer.log("input", brief=BRIEF, topics=[TOPIC])
    active = True

    async def consume() -> list[dict]:
        async def produce():
            nonlocal active
            await asyncio.sleep(0.12)
            tracer.log("llm_call", model="fake", structured=False, tool_calls=[], input_tokens=1, output_tokens=1)
            await asyncio.sleep(0.03)
            tracer.log("output", brand_profile={}, prompt_set={})
            active = False

        task = asyncio.create_task(produce())
        got = [
            e
            async for e in main.follow(
                tracer.events,
                live=lambda: active,
                stall_warn_s=0.05,
                stall_repeat_s=0.5,
            )
        ]
        await task
        return got

    got = asyncio.run(consume())
    stalls = [e for e in got if e.get("event") == "decision" and e.get("action") == "stall_warning"]
    assert len(stalls) >= 1
    assert stalls[0]["run_id"] == "r-stall"
    assert stalls[0]["idle_seconds"] >= 0
    assert got[-1]["event"] == "output"
    # Synthetic stall_warning must NOT pollute persisted tracer.events
    assert not any(e.get("action") == "stall_warning" for e in tracer.events)

def test_follow_never_emits_stall_warning_on_replay():
    events_list = [
        {"ts": "2026-12-16T00:00:00Z", "run_id": "r-replay", "event": "input"},
        {"ts": "2026-12-16T00:00:01Z", "run_id": "r-replay", "event": "decision", "action": "await_approval"},
    ]

    async def consume():
        return [e async for e in main.follow(events_list, live=False, stall_warn_s=0.01, stall_repeat_s=0.01)]

    got = asyncio.run(consume())
    assert [e["event"] for e in got] == ["input", "decision"]
    assert not any(e.get("action") == "stall_warning" for e in got)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/pytest.exe tests/test_app.py -k "stall_warning" -v`
Expected: FAIL (`TypeError: follow() got an unexpected keyword argument 'stall_warn_s'`).

- [ ] **Step 3: Implement SSE stall watchdog in `app/backend/main.py`**

In `app/backend/main.py`:
- Import `time` (if not already imported).
- Define `SSE_STALL_WARN_S = float(os.getenv("SSE_STALL_WARN_S", "45"))` and `SSE_STALL_REPEAT_S = float(os.getenv("SSE_STALL_REPEAT_S", "30"))`.
- Update `follow()`:
  - Track `last_activity = time.monotonic()` and `next_warn_at = stall_warn_s`.
  - Whenever at least one real event is yielded from `events`, update `last_activity = time.monotonic()` and reset `next_warn_at = stall_warn_s`.
  - When `still_live` is `True` and `stall_warn_s > 0`: compute `idle_s = time.monotonic() - last_activity`. If `idle_s >= next_warn_at`:
    - Extract `run_id = str(events[0].get("run_id", ""))` if `events` else `""`.
    - Yield synthetic `decision` event (`action="stall_warning"`, `idle_seconds=int(idle_s)`, `message=f"Phiên chạy chưa có phản hồi mới sau {int(idle_s)} giây (có thể đang chờ API hoặc giới hạn tốc độ)."`).
    - Advance `next_warn_at = idle_s + max(stall_repeat_s, POLL_S)`.
  - Sleep `min(POLL_S, max(0.01, stall_warn_s / 2))` when `stall_warn_s < POLL_S` (so fast unit tests don't block 200ms unnecessarily; otherwise `POLL_S`).

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/pytest.exe tests/test_app.py -v`
Expected: PASS (all existing + 2 new tests green).

- [ ] **Step 5: Commit**

```bash
git add app/backend/main.py tests/test_app.py
git commit -m "feat(backend): emit synthetic SSE stall_warning events on silent live runs"
```

---

### Task 4: Frontend Live Warning Banner, Quota Error Title & Client Silence Fallback

**Files:**
- Modify: `app/frontend/src/lib/events.ts:117-230`, append `getActiveRuntimeWarning`
- Modify: `app/frontend/src/api.ts:55-88`
- Modify: `app/frontend/src/state/workspaceContext.ts:7-13`, `71-76`
- Modify: `app/frontend/src/state/WorkspaceProvider.tsx:106-173`, `179-185`
- Modify: `app/frontend/src/components/RunProgressRail.tsx:21-96`
- Test: `app/frontend/src/lib/navigation.test.ts`

**Interfaces:**
- Consumes:
  - Trace/SSE events `error` with `reason="quota_exhausted"` (from Tasks 1–2)
  - Trace/SSE `decision` events with `action="llm_retry"` (`code`, `attempt`, `max_retries`, `wait_s`, `source`, `message`) (from Tasks 1–2)
  - Synthetic SSE `decision` events with `action="stall_warning"` (`idle_seconds`, `message`) (from Task 3)
- Produces:
  - `export type RuntimeWarning = { kind: 'retry' | 'stall'; title: string; message: string }` in `app/frontend/src/lib/events.ts`
  - `export function getActiveRuntimeWarning(events: TraceEvent[], runStatus: string): RuntimeWarning | null` in `app/frontend/src/lib/events.ts`
  - `watchRun(runId, onEvent, onLost, options?: { stallTimeoutMs?: number; onStall?: (idleMs: number) => void }): () => void` in `app/frontend/src/api.ts`
  - `WorkflowStreamState.stallNotice: string | null`
  - `RunProgressRail` displays `quota_exhausted` error banner and live yellow `alert--warning` banner during `running` state whenever a retry or stall warning is active.

- [ ] **Step 1: Write failing frontend tests in `app/frontend/src/lib/navigation.test.ts`**

Import `getActiveRuntimeWarning` from `./events.ts` and add tests:

```ts
test('describeEventMeta formats llm_retry and stall_warning as warnings', () => {
  const retryMeta = describeEventMeta({
    ts: 't0',
    run_id: 'r1',
    event: 'decision',
    action: 'llm_retry',
    source: 'llm',
    code: 429,
    attempt: 1,
    max_retries: 3,
    wait_s: 37,
    message: 'lỗi 429: rate limit',
  })
  assert.equal(retryMeta.tone, 'warning')
  assert.equal(retryMeta.icon, 'refresh')
  assert.match(retryMeta.text, /429/)
  assert.match(retryMeta.text, /37/)

  const stallMeta = describeEventMeta({
    ts: 't1',
    run_id: 'r1',
    event: 'decision',
    action: 'stall_warning',
    idle_seconds: 45,
    message: 'Phiên chạy chưa có phản hồi mới sau 45 giây.',
  })
  assert.equal(stallMeta.tone, 'warning')
  assert.equal(stallMeta.icon, 'alert')
  assert.match(stallMeta.text, /45/)
})

test('getActiveRuntimeWarning surfaces latest retry/stall while running and clears after progress or terminal status', () => {
  const retryEvt = {
    ts: 't1',
    run_id: 'r1',
    event: 'decision',
    action: 'llm_retry',
    code: 429,
    attempt: 1,
    max_retries: 3,
    wait_s: 30,
  }
  const active = getActiveRuntimeWarning([retryEvt], 'running')
  assert.equal(active?.kind, 'retry')
  assert.match(active?.message ?? '', /30/)

  const progressEvt = { ts: 't2', run_id: 'r1', event: 'llm_call', model: 'gemini', input_tokens: 10, output_tokens: 5 }
  assert.equal(getActiveRuntimeWarning([retryEvt, progressEvt], 'running'), null)
  assert.equal(getActiveRuntimeWarning([retryEvt], 'done'), null)
  assert.equal(getActiveRuntimeWarning([retryEvt], 'failed'), null)
})
```

- [ ] **Step 2: Run frontend unit tests to verify they fail**

Run: `node --test app/frontend/src/lib/navigation.test.ts`
Expected: FAIL (`SyntaxError: The requested module './events.ts' does not provide an export named 'getActiveRuntimeWarning'`).

- [ ] **Step 3: Implement frontend event formatting, watchdog fallback, and warning banner**

- **`app/frontend/src/lib/events.ts`**:
  - In `describeEventMeta()` under `case 'decision':`:
    - `case 'llm_retry':` return `{ text: ... , tone: 'warning', icon: 'refresh' }` displaying code (if present), attempt/max_retries, and wait_s (e.g. `API đang giới hạn tốc độ (lỗi ${code}), tự thử lại lần ${attempt}/${max_retries} sau ${wait_s}s…`, or fallback without code if network error).
    - `case 'stall_warning':` return `{ text: String(d.message || \`Phiên chạy chưa có phản hồi mới sau ${String(d.idle_seconds ?? '?')} giây…\`), tone: 'warning', icon: 'alert' }`.
  - Export `RuntimeWarning` type and `getActiveRuntimeWarning(events: TraceEvent[], runStatus: string): RuntimeWarning | null`:
    - Return `null` if `runStatus !== 'running'` or `events.length === 0`.
    - Inspect the last event `last = events[events.length - 1]`.
    - If `last.event === 'decision' && last.action === 'llm_retry'`: return `{ kind: 'retry', title: 'Đang chờ giới hạn tốc độ API (tự thử lại)', message: describeEventMeta(last).text }`.
    - If `last.event === 'decision' && last.action === 'stall_warning'`: return `{ kind: 'stall', title: 'Phiên chạy đang phản hồi chậm', message: describeEventMeta(last).text }`.
    - Otherwise return `null`.
- **`app/frontend/src/api.ts`**:
  - Add optional 4th parameter `options?: { stallTimeoutMs?: number; onStall?: (idleMs: number) => void }` to `watchRun()`.
  - If `options?.onStall` is provided, schedule a `setTimeout` (`stallTimeoutMs ?? 90_000`) that resets on every `onmessage`, clears on terminal/natural close, `onerror`, and returned cleanup function.
- **`app/frontend/src/state/workspaceContext.ts` & `WorkspaceProvider.tsx`**:
  - Add `stallNotice: string | null` to `WorkflowStreamState` (default `null` in `INITIAL_STREAM`).
  - In `attachWorkflowStream()`: pass `{ stallTimeoutMs: 90_000, onStall: (idleMs) => updateStream(...) }` to `watchRun()`, setting `stallNotice: \`Chưa nhận tín hiệu từ máy chủ trong ${Math.round(idleMs / 1000)} giây. Phiên có thể đang bị nghẽn hoặc chờ API.\``; clear `stallNotice: null` on every incoming SSE event and on reset/error.
- **`app/frontend/src/components/RunProgressRail.tsx`**:
  - Add `quota_exhausted: 'API đã hết hạn mức (Quota)'` to `ERROR_TITLES`.
  - Compute `const runtimeWarning = getActiveRuntimeWarning(events, status)`.
  - When `!errorEvent && !notice && status === 'running' && (runtimeWarning || stream.stallNotice)`, render `<div className="alert alert--warning" role="status">` with title (`runtimeWarning?.title ?? 'Phiên chạy đang phản hồi chậm'`) and message (`runtimeWarning?.message ?? stream.stallNotice`).

- [ ] **Step 4: Run frontend unit tests, lint, and production build**

Run:
```powershell
node --test app/frontend/src/lib/navigation.test.ts
Push-Location app/frontend; npm run lint; npm run build; Pop-Location
```
Expected: All 14+ unit tests PASS, `oxlint` passes with 0 errors, `tsc -b && vite build` succeeds.

- [ ] **Step 5: Run full repo verification (Python lint + full test suite)**

Run:
```powershell
.venv/Scripts/ruff.exe check .
.venv/Scripts/pytest.exe
```
Expected: `ruff` passes with 0 errors; all `pytest` tests pass.

- [ ] **Step 6: Commit**

```bash
git add app/frontend/src/lib/events.ts app/frontend/src/api.ts app/frontend/src/state/workspaceContext.ts app/frontend/src/state/WorkspaceProvider.tsx app/frontend/src/components/RunProgressRail.tsx app/frontend/src/lib/navigation.test.ts
git commit -m "feat(frontend): show quota errors, retry waits, and stall warnings live"
```
