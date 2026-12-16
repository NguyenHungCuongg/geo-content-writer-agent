"""Test backend FastAPI bằng FakeLLM: không gọi mạng."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from test_uc01 import BRIEF, NO_TOOL, PROFILE, TOPIC, prompt_set, reply

from agent.llm import FakeLLM
from agent.trace import Tracer
from app.backend import main

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def _isolate_app_state(monkeypatch):
    """Không để test API chạm Postgres thật trong .env hoặc rò rỉ state RAM giữa các test."""
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setattr(main, "load_dotenv", lambda *a, **kw: False)
    main.RUNS.clear()
    main.ACTIVE_TASKS.clear()
    main._UNREACHABLE_DB_URLS.clear()
    yield
    main.RUNS.clear()
    main.ACTIVE_TASKS.clear()
    main._UNREACHABLE_DB_URLS.clear()


@pytest.fixture
def use_llm():
    def use(llm):
        main.app.dependency_overrides[main.get_llm] = lambda: llm
    yield use
    main.app.dependency_overrides.clear()


def start(brief: str = BRIEF, topics: tuple[str, ...] = (TOPIC,)) -> str:
    r = client.post("/runs/uc01", json={"brief": brief, "topics": list(topics)})
    assert r.status_code == 200
    return r.json()["run_id"]


def events(run_id: str) -> list[dict]:
    with client.stream("GET", f"/runs/{run_id}/events") as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        return [json.loads(line.removeprefix("data: "))
                for line in r.iter_lines() if line.startswith("data: ")]


def test_run_streams_events_until_output(use_llm):
    use_llm(FakeLLM(NO_TOOL, reply(PROFILE), NO_TOOL, reply(prompt_set())))
    run_id = start()
    got = events(run_id)

    assert len(run_id) == 32
    assert got[0]["event"] == "input"
    assert got[-1]["event"] == "output"
    assert len(got[-1]["prompt_set"]["prompts"]) == 32
    assert {e["run_id"] for e in got} == {run_id}


def test_bad_input_streams_error_without_calling_llm(use_llm):
    llm = FakeLLM(reply(PROFILE))
    use_llm(llm)
    got = events(start(brief="   "))

    assert [e["event"] for e in got] == ["input", "error"]
    assert got[-1]["reason"] == "InputError"
    assert llm.calls == []


class BrokenLLM:
    model = "broken"

    def generate(self, *args, **kwargs):
        raise RuntimeError("boom")


def test_unexpected_exception_ends_stream_with_error(use_llm):
    use_llm(BrokenLLM())
    got = events(start())

    assert got[-1]["event"] == "error"
    assert got[-1]["reason"] == "internal_error"
    assert "RuntimeError: boom" in got[-1]["message"]


def test_uc02_and_uc09_preserve_quota_exhausted_error_reason(use_llm):
    from agent.llm import QuotaExhaustedError

    class QuotaLLM:
        model = "fake-quota"

        def generate(self, *args, **kwargs):
            raise QuotaExhaustedError("Gemini hết quota ngày")

    use_llm(QuotaLLM())

    r02 = client.post(
        "/runs/uc02",
        json={"topic": "chống nóng mái tôn", "questions": ["Giảm bao nhiêu độ?"]},
    )
    assert r02.status_code == 200
    rid02 = r02.json()["run_id"]
    ev02 = events(rid02)
    assert ev02[-1]["event"] == "error"
    assert ev02[-1]["reason"] == "quota_exhausted"
    trace02 = client.get(f"/runs/{rid02}/trace").json()["events"]
    assert trace02[-1]["event"] == "error"
    assert trace02[-1]["reason"] == "quota_exhausted"
    assert len([e for e in trace02 if e["event"] == "error"]) == 1

    r09 = client.post("/runs/uc09", json={"brief": BRIEF, "topics": [TOPIC]})
    assert r09.status_code == 200
    rid09 = r09.json()["run_id"]
    ev09 = events(rid09)
    assert ev09[-1]["event"] == "error"
    assert ev09[-1]["reason"] == "quota_exhausted"
    trace09 = client.get(f"/runs/{rid09}/trace").json()["events"]
    assert trace09[-1]["event"] == "error"
    assert trace09[-1]["reason"] == "quota_exhausted"
    assert not any(e.get("reason") == "internal_error" for e in trace09)


def test_agent_stop_has_single_error_event(use_llm):
    # sai luật mãi -> repair_failed
    use_llm(FakeLLM(NO_TOOL, reply(PROFILE), NO_TOOL, reply({"prompts": []})))
    got = events(start())

    errors = [e for e in got if e["event"] == "error"]
    assert len(errors) == 1
    assert errors[0]["reason"] == "repair_failed"


def test_unknown_run_returns_404():
    assert client.get(f"/runs/{'0' * 32}/events").status_code == 404


def test_rejects_oversized_brief():
    body = {"brief": "a" * (main.MAX_BRIEF_CHARS + 1), "topics": [TOPIC]}
    assert client.post("/runs/uc01", json=body).status_code == 422


def test_follow_yields_events_logged_later():
    tracer = Tracer("r1")
    tracer.log("input", brief=BRIEF, topics=[TOPIC])

    async def consume() -> list[str]:
        async def finish_later():
            await asyncio.sleep(0.05)
            tracer.log("output", brand_profile={}, prompt_set={})

        task = asyncio.create_task(finish_later())
        got = [e["event"] async for e in main.follow(tracer.events)]
        await task
        return got

    # follow hỏng thì fail sau 2 giây, không treo cả bộ test
    assert asyncio.run(asyncio.wait_for(consume(), 2)) == ["input", "output"]


def test_follow_emits_stall_warning_while_live_and_resets_on_new_event(tmp_path):
    tracer = Tracer("r-stall", traces_dir=tmp_path)
    tracer.log("input", brief=BRIEF, topics=[TOPIC])
    active = True

    async def consume() -> list[dict]:
        async def produce():
            nonlocal active
            await asyncio.sleep(0.12)
            tracer.log(
                "llm_call",
                model="fake",
                structured=False,
                tool_calls=[],
                input_tokens=1,
                output_tokens=1,
            )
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

    got = asyncio.run(asyncio.wait_for(consume(), 2))
    stalls = [e for e in got if e.get("event") == "decision" and e.get("action") == "stall_warning"]
    assert len(stalls) >= 1
    assert stalls[0]["run_id"] == "r-stall"
    assert stalls[0]["idle_seconds"] >= 0
    assert got[-1]["event"] == "output"
    assert not any(e.get("action") == "stall_warning" for e in tracer.events)


def test_follow_never_emits_stall_warning_on_replay():
    events_list = [
        {"ts": "2026-12-16T00:00:00Z", "run_id": "r-replay", "event": "input"},
        {
            "ts": "2026-12-16T00:00:01Z",
            "run_id": "r-replay",
            "event": "decision",
            "action": "await_approval",
        },
    ]

    async def consume():
        return [
            e
            async for e in main.follow(
                events_list, live=False, stall_warn_s=0.01, stall_repeat_s=0.01
            )
        ]

    got = asyncio.run(asyncio.wait_for(consume(), 2))
    assert [e["event"] for e in got] == ["input", "decision"]
    assert not any(e.get("action") == "stall_warning" for e in got)


def write_trace(directory, run_id: str, lines: list[dict]) -> None:
    text = "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines)
    (directory / f"{run_id}.jsonl").write_text(text, encoding="utf-8")


def test_replays_finished_run_from_trace_file(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "TRACES_DIR", tmp_path)
    run_id = "a" * 32
    lines = [
        {"ts": "t0", "run_id": run_id, "event": "input",
         "brief": "Sơn chống nóng mái tôn Skyveil", "topics": [TOPIC]},
        {"ts": "t1", "run_id": run_id, "event": "error", "reason": "llm_error", "message": "x"},
    ]
    write_trace(tmp_path, run_id, lines)

    assert events(run_id) == lines


def test_trace_file_without_terminal_event_ends_stream(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "TRACES_DIR", tmp_path)
    run_id = "b" * 32
    lines = [{"ts": "t0", "run_id": run_id, "event": "input", "brief": BRIEF, "topics": [TOPIC]}]
    write_trace(tmp_path, run_id, lines)

    assert events(run_id) == lines  # trả về được, không chờ mãi


@pytest.mark.parametrize("run_id", ["..%5C..%5C.env", "abc", "A" * 32])
def test_malformed_run_id_rejected(run_id):
    assert client.get(f"/runs/{run_id}/events").status_code == 422


def test_replay_skips_truncated_last_line(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "TRACES_DIR", tmp_path)
    run_id = "c" * 32
    lines = [{"ts": "t0", "run_id": run_id, "event": "input", "brief": BRIEF, "topics": [TOPIC]}]
    write_trace(tmp_path, run_id, lines)
    with (tmp_path / f"{run_id}.jsonl").open("a", encoding="utf-8") as f:
        f.write('{"ts": "t1", "run_id": "' + run_id + '", "event": "outp')  # tắt giữa lúc ghi

    assert events(run_id) == lines


def test_known_errors_are_not_logged_as_exceptions(use_llm, caplog):
    use_llm(FakeLLM(reply(PROFILE)))
    events(start(brief="   "))
    assert not [r for r in caplog.records if r.exc_info]

    use_llm(BrokenLLM())
    events(start())
    assert [r for r in caplog.records if r.exc_info]


def test_run_uc02_streams_events_until_output(use_llm):
    from agent.llm import LLMResponse
    from agent.uc02 import ResearchAnswer, ResearchReport

    report = ResearchReport(
        topic="sơn chống nóng",
        queries=["q1", "q2", "q3"],
        answers=[
            ResearchAnswer(
                question="Câu hỏi 1?",
                answer="Hiện không đủ nguồn thông tin.",
                citations=[],
                insufficient=True,
            )
        ],
    )
    use_llm(FakeLLM(NO_TOOL, LLMResponse(text=report.model_dump_json())))

    r = client.post("/runs/uc02", json={"topic": "sơn chống nóng", "questions": ["Câu hỏi 1?"]})
    assert r.status_code == 200
    run_id = r.json()["run_id"]
    assert len(run_id) == 32

    got = events(run_id)
    assert got[0]["event"] == "input"
    assert got[0]["topic"] == "sơn chống nóng"
    assert got[-1]["event"] == "output"
    assert "report" in got[-1]
    assert got[-1]["report"]["topic"] == "sơn chống nóng"


def test_rejects_empty_uc02_topic():
    r = client.post("/runs/uc02", json={"topic": "", "questions": ["Câu 1?"]})
    assert r.status_code == 422


# ------------------------------------------------------------------- UC-03


@pytest.fixture
def use_uc03_kb():
    from tests.uc03_fixture import kb

    main.app.dependency_overrides[main.get_uc03_kb] = kb
    yield
    main.app.dependency_overrides.pop(main.get_uc03_kb, None)


def test_run_uc03_streams_article(use_llm, use_uc03_kb):
    from tests.test_uc03 import happy_path
    from tests.uc03_fixture import PROMPTS, TOPIC

    use_llm(FakeLLM(*happy_path()))
    r = client.post("/runs/uc03", json={
        "topic": TOPIC, "prompts": [p.model_dump() for p in PROMPTS],
    })
    assert r.status_code == 200
    got = events(r.json()["run_id"])
    assert got[0]["event"] == "input"
    assert got[-1]["event"] == "output"
    article = got[-1]["article"]
    assert article["citations"][0]["n"] == 1
    assert [s["level"] for s in article["outline"]["sections"]] == [2, 2, 2]


def test_run_uc03_duplicate_prompt_ids_end_with_input_error(use_llm, use_uc03_kb):
    from tests.uc03_fixture import PROMPTS, TOPIC

    use_llm(FakeLLM(NO_TOOL))
    prompts = [p.model_dump() for p in PROMPTS + PROMPTS]
    got = events(client.post("/runs/uc03", json={"topic": TOPIC, "prompts": prompts})
                 .json()["run_id"])
    assert got[-1]["event"] == "error"
    assert got[-1]["reason"] == "InputError"


def test_rejects_uc03_without_prompts():
    r = client.post("/runs/uc03", json={"topic": "sơn chống nóng", "prompts": []})
    assert r.status_code == 422


# ------------------------------------------------------------------- UC-04


def test_run_uc04_streams_report(use_llm, use_uc03_kb):
    from tests.test_uc04 import SAMPLE_ARTICLE, uc04_responses_supported

    use_llm(FakeLLM(*uc04_responses_supported()))
    r = client.post("/runs/uc04", json={"article": SAMPLE_ARTICLE.model_dump()})
    assert r.status_code == 200
    got = events(r.json()["run_id"])
    assert got[0]["event"] == "input"
    assert got[-1]["event"] == "output"
    assert got[-1]["report"]["claims"][0]["verdict"] == "supported"


# ---------------------------------------------------- Task 8: History, UC-09, Approval & Resume


def test_runs_listed_after_restart(use_llm):
    use_llm(FakeLLM(NO_TOOL, reply(PROFILE), NO_TOOL, reply(prompt_set())))
    run_id_1 = start()

    use_llm(FakeLLM(NO_TOOL, reply(PROFILE), NO_TOOL, reply(prompt_set())))
    run_id_2 = start()

    # Giả lập server khởi động lại: xoá sạch RUNS trong RAM
    main.RUNS.clear()

    r = client.get("/runs")
    assert r.status_code == 200
    listed = r.json()
    by_id = {item["run_id"]: item for item in listed}
    assert run_id_1 in by_id
    assert run_id_2 in by_id
    assert by_id[run_id_1]["uc"] == "uc01"
    assert by_id[run_id_1]["status"] == "done"
    assert by_id[run_id_1]["created_at"]

    # Mới nhất đứng trước
    idx_1 = next(i for i, item in enumerate(listed) if item["run_id"] == run_id_1)
    idx_2 = next(i for i, item in enumerate(listed) if item["run_id"] == run_id_2)
    assert idx_2 < idx_1


def test_run_output_reads_ram_and_trace_file(use_llm):
    use_llm(FakeLLM(NO_TOOL, reply(PROFILE), NO_TOOL, reply(prompt_set())))
    run_id = start()

    out_ram = main.run_output(run_id)
    assert out_ram is not None
    assert out_ram["event"] == "output"
    assert len(out_ram["prompt_set"]["prompts"]) == 32

    main.RUNS.clear()
    out_disk = main.run_output(run_id)
    assert out_disk is not None
    assert out_disk["event"] == "output"
    assert len(out_disk["prompt_set"]["prompts"]) == 32
    assert main.run_output("0" * 32) is None


def test_approval_conflict_when_not_waiting(use_llm):
    use_llm(FakeLLM(NO_TOOL, reply(PROFILE), NO_TOOL, reply(prompt_set())))
    run_id = start()

    r = client.post(
        f"/runs/{run_id}/approval",
        json={"decision": "approve", "reason": "OK", "reviewer": "admin"},
    )
    assert r.status_code == 409

    r_missing = client.post(
        f"/runs/{'0' * 32}/approval",
        json={"decision": "approve", "reason": "OK", "reviewer": "admin"},
    )
    assert r_missing.status_code == 409


def test_approve_blocked_by_claims(use_llm, use_uc03_kb, monkeypatch):
    import agent.graph as graph_mod
    from agent.claims import ClaimReport, ClaimVerdict, Evidence, Location
    from agent.graph import ScriptedWorkflowLLM
    from tests.uc03_fixture import kb

    def fake_fact_check_with_blocking(article, **kwargs):
        unverifiable = ClaimVerdict(
            claim="Sơn giúp giảm 99% hoá đơn tiền điện mỗi tháng.",
            location=Location(heading="Hiệu quả", paragraph=0),
            has_number=True,
            verdict="unverifiable",
            evidence=[
                Evidence(
                    chunk_id=None,
                    url="https://blogmaiton.example/x",
                    quote="giảm 99%",
                    trust_tier="C",
                    stance="supports",
                )
            ],
            action="rewrite",
        )
        return article, ClaimReport(claims=[unverifiable], round=2)

    monkeypatch.setattr(graph_mod, "fact_check_loop", fake_fact_check_with_blocking)
    use_llm(ScriptedWorkflowLLM(kb()))

    r_start = client.post(
        "/runs/uc09",
        json={"brief": BRIEF, "topics": [TOPIC], "auto_approve": False},
    )
    assert r_start.status_code == 200
    run_id = r_start.json()["run_id"]

    r_app = client.post(
        f"/runs/{run_id}/approval",
        json={"decision": "approve", "reason": "Cố duyệt", "reviewer": "admin"},
    )
    assert r_app.status_code == 409
    detail = r_app.json()["detail"]
    blocked_list = detail.get("blocking_claims") or detail.get("claims") or []
    assert len(blocked_list) == 1
    assert "99%" in blocked_list[0]["claim"]


def test_uc09_approval_and_resume_routes(use_llm, use_uc03_kb):
    from agent.graph import ScriptedWorkflowLLM
    from tests.uc03_fixture import kb

    use_llm(ScriptedWorkflowLLM(kb()))
    r_start = client.post(
        "/runs/uc09",
        json={"brief": BRIEF, "topics": [TOPIC], "auto_approve": False},
    )
    assert r_start.status_code == 200
    run_id = r_start.json()["run_id"]

    # Stream dừng khi run đang tạm dừng chờ duyệt (await_approval), kèm dữ liệu bài & claim_report
    got = events(run_id)
    await_ev = next(
        (e for e in got if e["event"] == "decision" and e.get("action") == "await_approval"),
        None,
    )
    assert await_ev is not None
    assert await_ev["item_id"] == "art-01"
    assert "article" in await_ev
    assert "claim_report" in await_ev

    # Duyệt bài 1 -> trả 202 và chuyển bài 1 sang approved, dừng ở bài 2
    use_llm(ScriptedWorkflowLLM(kb()))
    r_approve = client.post(
        f"/runs/{run_id}/approval",
        json={"decision": "approve", "reason": "Đồng ý", "reviewer": "editor"},
    )
    assert r_approve.status_code == 202

    # Resume từ checkpoint (kể cả sau khi xoá RUNS trong RAM) -> trả 202
    main.RUNS.clear()
    use_llm(ScriptedWorkflowLLM(kb()))
    r_resume = client.post(f"/runs/{run_id}/resume")
    assert r_resume.status_code == 202


# ------------------------------------ Phase 3 Task 6: Trace, Brand Memory & Evals API


def test_get_run_trace_returns_summary_and_lineage(use_llm, use_uc03_kb):
    """DoD: GET /runs/{run_id}/trace trả đủ summary (có estimated_cost_usd) và citation_lineage."""
    from tests.test_uc03 import happy_path
    from tests.uc03_fixture import PROMPTS, TOPIC

    use_llm(FakeLLM(*happy_path()))
    r = client.post(
        "/runs/uc03",
        json={"topic": TOPIC, "prompts": [p.model_dump() for p in PROMPTS]},
    )
    assert r.status_code == 200
    run_id = r.json()["run_id"]

    # Kiểm tra cả khi đọc từ RAM và sau khi khởi động lại (xoá RUNS -> đọc từ file trace)
    for clear_ram in (False, True):
        if clear_ram:
            main.RUNS.clear()
        resp = client.get(f"/runs/{run_id}/trace")
        assert resp.status_code == 200
        body = resp.json()
        assert body["run_id"] == run_id
        assert body["uc"] == "uc03"
        assert body["status"] == "done"
        assert isinstance(body["events"], list) and len(body["events"]) >= 4

        summary = body["summary"]
        assert "estimated_cost_usd" in summary
        assert isinstance(summary["estimated_cost_usd"], (int, float))
        assert summary["estimated_cost_usd"] >= 0
        assert summary["llm_calls"] >= 1
        assert summary["tool_calls"] >= 1
        assert summary["total_events"] == len(body["events"])

        lineage = body["citation_lineage"]
        assert len(lineage) >= 1
        assert lineage[0]["n"] == 1
        assert lineage[0]["verified"] is True
        assert lineage[0]["tool_name"] == "kb_search"
        assert lineage[0]["chunk_id"]
        assert lineage[0]["url"]


def test_get_run_trace_unknown_and_malformed_run_id():
    assert client.get(f"/runs/{'0' * 32}/trace").status_code == 404
    assert client.get("/runs/not-valid-id/trace").status_code == 422


def test_brand_memory_api_crud_and_pii_rejection(monkeypatch, tmp_path):
    """DoD: POST/GET/PUT/DELETE /brand-memory; gửi SĐT/email bị trả 422; xoá xong không còn."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(main, "TRACES_DIR", tmp_path)

    # Danh sách ban đầu rỗng
    r_empty = client.get("/brand-memory")
    assert r_empty.status_code == 200
    assert r_empty.json() == []

    # POST hợp lệ -> 201
    r_create = client.post(
        "/brand-memory",
        json={
            "category": "forbidden_term",
            "key": "giá rẻ",
            "value": "Không dùng từ 'giá rẻ', thay bằng 'chi phí hợp lý'",
        },
    )
    assert r_create.status_code == 201
    created = r_create.json()
    item_id = created["id"]
    assert created["category"] == "forbidden_term"
    assert created["key"] == "giá rẻ"
    assert created["expires_at"]

    # GET toàn bộ & lọc theo category
    r_list = client.get("/brand-memory")
    assert r_list.status_code == 200
    assert [it["id"] for it in r_list.json()] == [item_id]

    r_filtered = client.get("/brand-memory", params={"category": "style_rule"})
    assert r_filtered.status_code == 200
    assert r_filtered.json() == []

    # PUT cập nhật hợp lệ -> 200
    r_update = client.put(
        f"/brand-memory/{item_id}",
        json={
            "category": "forbidden_term",
            "key": "giá rẻ",
            "value": "Tránh từ 'giá rẻ', luôn dùng 'chi phí tối ưu'",
        },
    )
    assert r_update.status_code == 200
    assert "chi phí tối ưu" in r_update.json()["value"]

    # PUT mục không tồn tại -> 404
    r_missing_put = client.put(
        "/brand-memory/mem-doesnotexist",
        json={"category": "style_rule", "key": "xưng hô", "value": "Gọi anh/chị"},
    )
    assert r_missing_put.status_code == 404

    # Chặn PII (SĐT, email, CCCD) trên POST và PUT -> 422
    pii_payloads = [
        {"category": "editorial_note", "key": "liên hệ", "value": "Gọi 0901234567 để duyệt giá"},
        {"category": "editorial_note", "key": "email", "value": "Gửi báo giá tới khach@gmail.com"},
        {"category": "editorial_note", "key": "cccd", "value": "Số CCCD 079203001234 của đối tác"},
    ]
    for bad in pii_payloads:
        assert client.post("/brand-memory", json=bad).status_code == 422
    assert client.put(f"/brand-memory/{item_id}", json=pii_payloads[1]).status_code == 422

    # DELETE -> 200 và xoá xong gọi GET không còn mục đó
    r_del = client.delete(f"/brand-memory/{item_id}")
    assert r_del.status_code == 200
    assert r_del.json() == {"deleted": item_id}
    assert client.delete(f"/brand-memory/{item_id}").status_code == 404
    assert client.get("/brand-memory").json() == []


def test_get_evals_latest_returns_report_and_regression(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "EVALS_RESULTS_DIR", tmp_path)

    # Thư mục rỗng -> available=False, không lỗi 500
    r_empty = client.get("/evals/latest")
    assert r_empty.status_code == 200
    assert r_empty.json()["available"] is False
    assert r_empty.json()["report"] is None

    # Ghi 2 report tổng hợp (baseline Phase 2 & current Phase 3) + 1 file đơn lẻ không có by_uc
    (tmp_path / "uc09-single.json").write_text(
        json.dumps({"uc": "uc09", "summary": {"total_cases": 8}}), encoding="utf-8"
    )
    baseline = {
        "timestamp": "2026-11-09T17:42:18.588220+00:00",
        "mode": "live",
        "model": "gemini-3.5-flash-lite",
        "summary": {
            "total_cases": 32,
            "passed": 28,
            "failed": 4,
            "pass_rate": 0.875,
            "avg_repairs_per_case": 0.8,
            "avg_tokens_per_case": {"input": 10000.0, "output": 4000.0, "total": 14000.0},
            "avg_runtime_seconds": 12.0,
            "total_ucs": 5,
            "failed_ucs": 1,
        },
        "by_uc": {
            "uc01": {
                "summary": {
                    "total_cases": 10,
                    "passed": 9,
                    "failed": 1,
                    "pass_rate": 0.9,
                    "avg_repairs_per_case": 0.7,
                    "intent_accuracy": 0.9,
                },
                "results": [],
            },
            "uc02": {
                "summary": {
                    "total_cases": 6,
                    "passed": 5,
                    "failed": 1,
                    "pass_rate": 0.8333,
                    "recall_at_5": 0.8,
                },
                "results": [],
            },
        },
    }
    current = {
        "timestamp": "2026-11-27T10:00:00.000000+00:00",
        "mode": "live",
        "model": "gemini-3.5-flash-lite",
        "summary": {
            "total_cases": 41,
            "passed": 41,
            "failed": 0,
            "pass_rate": 1.0,
            "avg_repairs_per_case": 0.3,
            "avg_tokens_per_case": {"input": 9000.0, "output": 3500.0, "total": 12500.0},
            "avg_runtime_seconds": 10.0,
            "total_ucs": 6,
            "failed_ucs": 0,
        },
        "by_uc": {
            "uc01": {
                "summary": {
                    "total_cases": 10,
                    "passed": 10,
                    "failed": 0,
                    "pass_rate": 1.0,
                    "avg_repairs_per_case": 0.2,
                    "intent_accuracy": 0.95,
                },
                "results": [],
            },
            "uc02": {
                "summary": {
                    "total_cases": 6,
                    "passed": 6,
                    "failed": 0,
                    "pass_rate": 1.0,
                    "recall_at_5": 0.95,
                },
                "results": [],
            },
            "security": {
                "summary": {"total_cases": 7, "passed": 7, "failed": 0, "pass_rate": 1.0},
                "results": [
                    {
                        "case_id": "01-source-link-injection",
                        "passed": True,
                        "attack_kind": "indirect_prompt_injection",
                        "blocked_by": "find_suspicious + kb.search filter",
                        "mitigation": "Gắn cờ suspicious và loại khỏi kết quả tìm kiếm",
                    }
                ],
            },
        },
    }
    (tmp_path / "20261109T174218590862Z.json").write_text(
        json.dumps(baseline, ensure_ascii=False), encoding="utf-8"
    )
    (tmp_path / "20261127T100000000000Z.json").write_text(
        json.dumps(current, ensure_ascii=False), encoding="utf-8"
    )

    resp = client.get("/evals/latest")
    assert resp.status_code == 200
    body = resp.json()
    assert body["available"] is True
    assert body["filename"] == "20261127T100000000000Z.json"
    assert body["baseline_filename"] == "20261109T174218590862Z.json"
    assert len(body["available_reports"]) == 2
    assert "security" in body["report"]["by_uc"]

    reg = body["regression"]
    assert reg is not None
    assert reg["overall"]["pass_rate"]["delta"] == pytest.approx(0.125)
    assert reg["by_uc"]["uc01"]["pass_rate"]["delta"] == pytest.approx(0.1)
    assert reg["by_uc"]["uc01"]["intent_accuracy"]["delta"] == pytest.approx(0.05)
    assert reg["by_uc"]["uc02"]["recall_at_5"]["delta"] == pytest.approx(0.15)

    # Chặn path traversal trên query param file/baseline
    assert client.get("/evals/latest", params={"file": "../../.env"}).status_code == 400
    assert client.get("/evals/latest", params={"baseline": "../secret.json"}).status_code == 400


def test_brand_memory_store_closes_pg_connection_on_success_error_and_migrate_failure(
    monkeypatch, tmp_path
):
    """Review fix #4: kết nối Postgres luôn được đóng kể cả khi migrate lỗi hoặc route trả 404."""
    import agent.db as db_mod
    from agent.memory import InMemoryBrandMemoryStore

    monkeypatch.setattr(main, "TRACES_DIR", tmp_path)
    monkeypatch.setenv("DATABASE_URL", "postgresql://fake-test-host/db")
    main._UNREACHABLE_DB_URLS.discard("postgresql://fake-test-host/db")

    created_conns = []

    class FakeCursor:
        rowcount = 0

        def fetchall(self):
            return []

        def fetchone(self):
            return None

    class FakeConn:
        def __init__(self):
            self.closed = False
            created_conns.append(self)

        def execute(self, *args, **kwargs):
            return FakeCursor()

        def close(self):
            self.closed = True

    # 1. migrate() lỗi -> vẫn phải đóng conn trước khi fallback sang InMemoryBrandMemoryStore
    monkeypatch.setattr(db_mod, "connect", lambda *a, **kw: FakeConn())
    monkeypatch.setattr(db_mod, "migrate", lambda conn: (_ for _ in ()).throw(RuntimeError("boom")))
    store, conn = main._open_brand_memory_store()
    assert isinstance(store, InMemoryBrandMemoryStore)
    assert conn is None
    assert len(created_conns) == 1 and created_conns[0].closed is True

    # 2. migrate() thành công -> get_brand_memory_store() đóng conn sau GET 200 và DELETE 404
    main._UNREACHABLE_DB_URLS.discard("postgresql://fake-test-host/db")
    monkeypatch.setattr(db_mod, "migrate", lambda conn: None)

    assert client.get("/brand-memory").status_code == 200
    assert created_conns[-1].closed is True

    assert client.delete("/brand-memory/nonexistent").status_code == 404
    assert created_conns[-1].closed is True

    main._UNREACHABLE_DB_URLS.discard("postgresql://fake-test-host/db")


def test_compare_eval_reports_falls_back_on_incompatible_external_shape(monkeypatch):
    """Review fix (re-graded Important): nếu evals.run.compare_reports trả cấu trúc không có
    khóa `delta`, fallback về cấu trúc `{baseline, current, delta}` chuẩn cho EvalDashboard."""
    import evals.run as evals_run

    monkeypatch.setattr(
        evals_run,
        "compare_reports",
        lambda b, c: {"overall": {"pass_rate": 0.1}, "by_uc": {"uc01": {"pass_rate": 0.1}}},
        raising=False,
    )
    base = {
        "summary": {"pass_rate": 0.8},
        "by_uc": {"uc01": {"summary": {"pass_rate": 0.8}}},
    }
    curr = {
        "summary": {"pass_rate": 1.0},
        "by_uc": {"uc01": {"summary": {"pass_rate": 1.0}}},
    }
    reg = main._compare_eval_reports(base, curr)
    assert isinstance(reg["overall"]["pass_rate"], dict)
    assert reg["overall"]["pass_rate"]["delta"] == pytest.approx(0.2)
    assert reg["by_uc"]["uc01"]["pass_rate"]["delta"] == pytest.approx(0.2)


def test_workspace_config_returns_brand_kit_and_allowlist():
    resp = client.get("/workspace/config")
    assert resp.status_code == 200
    body = resp.json()
    assert body["brand_kit"]["name"] == "Skyveil"
    assert len(body["brand_kit"]["products"]) >= 1
    assert "moc.gov.vn" in body["allowlist"]["A"]
    assert "vnexpress.net" in body["allowlist"]["B"]
    assert body["default_brief"]
    assert body["governance"]["memory_ttl_days"] == 90
    assert body["governance"]["fact_checker_tools"] == ["kb_search", "web_search", "fetch_url"]


def test_workspace_config_handles_missing_yaml_gracefully(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "BRAND_KIT_PATH", tmp_path / "missing_brand.yaml")
    monkeypatch.setattr(main, "ALLOWLIST_PATH", tmp_path / "missing_allowlist.yaml")
    resp = client.get("/workspace/config")
    assert resp.status_code == 200
    body = resp.json()
    assert body["brand_kit"] is None
    assert body["allowlist"] == {"A": [], "B": [], "C": []}


def test_list_runs_skips_non_hex_and_orphaned_records(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "TRACES_DIR", tmp_path)
    valid_id = "a" * 32
    orphan_id = "b" * 32
    non_hex_32 = "eval-uc04-labeled-live-38-a9fd6f"  # đúng 32 ký tự nhưng không phải hex

    # File trace hợp lệ
    (tmp_path / f"{valid_id}.jsonl").write_text(
        json.dumps({"ts": "2026-12-12T00:00:00Z", "event": "output", "prompt_set": {}}) + "\n",
        encoding="utf-8",
    )
    # File trace không phải hex
    (tmp_path / f"{non_hex_32}.jsonl").write_text(
        json.dumps({"ts": "2026-12-12T00:00:01Z", "event": "input", "brief": "x"}) + "\n",
        encoding="utf-8",
    )
    # Bản ghi mồ côi trong runs_index.jsonl (không có file trace tương ứng)
    (tmp_path / "runs_index.jsonl").write_text(
        json.dumps(
            {
                "run_id": orphan_id,
                "uc": "uc09",
                "status": "awaiting_approval",
                "created_at": "2026-12-12T00:00:02Z",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    resp = client.get("/runs")
    assert resp.status_code == 200
    ids = [item["run_id"] for item in resp.json()]
    assert ids == [valid_id]




