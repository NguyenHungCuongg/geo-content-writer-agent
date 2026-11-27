"""Test trace ghi ra file JSONL: tiếng Việt, run lỗi, định dạng."""

import json
from pathlib import Path
from uuid import uuid4

import pytest

from agent.trace import EVENTS, TRACES_DIR, Tracer


def read_records(path):
    """Đọc file JSONL, trả về danh sách dict."""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").strip().splitlines()]


# --- DoD bắt buộc ---


def test_trace_writes_vietnamese(tmp_path):
    """DoD: ghi 'Sơn chống nóng mái tôn Skyveil' rồi đọc lại đúng."""
    tracer = Tracer("vn", traces_dir=tmp_path)
    tracer.log("input", text="Sơn chống nóng mái tôn Skyveil")

    records = read_records(tmp_path / "vn.jsonl")
    assert records[0]["text"] == "Sơn chống nóng mái tôn Skyveil"


def test_error_run_still_traced(tmp_path):
    """DoD: run lỗi vẫn có dòng event='error' trong file."""
    tracer = Tracer("err", traces_dir=tmp_path)
    tracer.log("input", brief="test")
    tracer.log("error", reason="llm_error", message="Gemini lỗi 500")

    events = [r["event"] for r in read_records(tmp_path / "err.jsonl")]
    assert events == ["input", "error"]


# --- Test bổ sung ---


def test_file_created_on_first_log(tmp_path):
    """File chưa có trước khi log, có ngay sau log đầu tiên."""
    path = tmp_path / "new.jsonl"
    tracer = Tracer("new", traces_dir=tmp_path)
    assert not path.exists()

    tracer.log("input", x=1)
    assert path.exists()


def test_every_line_is_valid_json_with_required_fields(tmp_path):
    """Mỗi dòng parse được thành JSON và có đủ ts, run_id, event."""
    tracer = Tracer("schema", traces_dir=tmp_path)
    tracer.log("input", brief="hello")
    tracer.log("llm_call", model="fake", input_tokens=10, output_tokens=5,
               structured=False, tool_calls=[])
    tracer.log("tool_call", name="echo", args={"n": 1}, ok=True,
               data={"n": 1}, error=None, duration_ms=3)
    tracer.log("output", result="done")

    for record in read_records(tmp_path / "schema.jsonl"):
        assert "ts" in record
        assert record["run_id"] == "schema"
        assert record["event"] in EVENTS


def test_run_id_matches_in_every_record(tmp_path):
    """run_id trong file phải khớp với tracer.run_id."""
    tracer = Tracer("abc123", traces_dir=tmp_path)
    tracer.log("input", x=1)
    tracer.log("decision", action="repair", attempt=1, error="sai schema")
    tracer.log("output", x=2)

    for record in read_records(tmp_path / "abc123.jsonl"):
        assert record["run_id"] == "abc123"


def test_invalid_event_rejected_no_file_written(tmp_path):
    """Event không hợp lệ vẫn bị ValueError, không ghi gì vào file."""
    tracer = Tracer("bad", traces_dir=tmp_path)
    with pytest.raises(ValueError, match="event không hợp lệ"):
        tracer.log("khong_ton_tai", data="x")

    assert not (tmp_path / "bad.jsonl").exists()
    assert tracer.events == []


def test_write_failure_does_not_break_run(tmp_path):
    """Không ghi được file thì run vẫn chạy và event vẫn vào bộ nhớ (app stream từ đó)."""
    blocker = tmp_path / "not_a_dir"
    blocker.write_text("x", encoding="utf-8")
    tracer = Tracer("x", traces_dir=blocker)

    tracer.log("error", reason="llm_error", message="x")
    assert [e["event"] for e in tracer.events] == ["error"]


def test_default_dir_is_repo_traces():
    """Backend phát lại trace từ <gốc repo>/traces, không phụ thuộc thư mục đang chạy."""
    assert TRACES_DIR == Path(__file__).resolve().parents[1] / "traces"


def test_rejected_run_uc01_writes_trace_file(tmp_path):
    """run_uc01 thật (chặn ở bước kiểm input) vẫn để lại file trace có input và error."""
    from agent.llm import FakeLLM
    from agent.uc01 import InputError, run_uc01

    tracer = Tracer(uuid4().hex, traces_dir=tmp_path)
    with pytest.raises(InputError):
        run_uc01("   ", ["sơn chống nóng mái tôn"], llm=FakeLLM(), tracer=tracer)

    records = read_records(tracer.path)
    assert [r["event"] for r in records] == ["input", "error"]
    assert records == tracer.events


def test_node_event_and_resume_append(tmp_path):
    """Task 7: event 'node' được chấp nhận và resume ghi tiếp vào cùng file trace."""
    t1 = Tracer("run09", traces_dir=tmp_path)
    t1.log("input", uc="uc09")
    t1.log("node", name="write", status="start", item_id="item-1")

    t2 = Tracer("run09", traces_dir=tmp_path)
    assert len(t2.events) == 2
    t2.log("node", name="write", status="end", item_id="item-1")
    t2.log("output", uc="uc09")

    records = read_records(tmp_path / "run09.jsonl")
    assert [r["event"] for r in records] == ["input", "node", "node", "output"]
    assert records[1]["name"] == "write" and records[1]["status"] == "start"
    assert records[2]["status"] == "end" and records[2]["item_id"] == "item-1"


# --- Phase 3 Task 6: estimate_cost_usd, summarize_trace, trace_citation_lineage ---


def test_estimate_cost_usd_default_and_models():
    from agent.trace import estimate_cost_usd

    # Mặc định: $0.10 / 1M input, $0.40 / 1M output
    assert estimate_cost_usd(1_000_000, 1_000_000) == pytest.approx(0.50)
    assert estimate_cost_usd(500_000, 250_000, "gemini-3.5-flash-lite") == pytest.approx(0.15)
    assert estimate_cost_usd(0, 0) == 0.0
    assert estimate_cost_usd(-100, -50) == 0.0

    flash_cost = estimate_cost_usd(1_000_000, 1_000_000, "gemini-2.5-flash")
    pro_cost = estimate_cost_usd(1_000_000, 1_000_000, "gemini-2.5-pro")
    assert flash_cost > 0.50
    assert pro_cost > flash_cost


def test_summarize_trace_counts_tokens_cost_handoffs_and_status():
    from agent.trace import summarize_trace

    events = [
        {"ts": "2026-11-27T10:00:00+00:00", "run_id": "r1", "event": "input", "uc": "uc09"},
        {
            "ts": "2026-11-27T10:00:00.100000+00:00",
            "run_id": "r1",
            "event": "node",
            "name": "write",
            "status": "start",
        },
        {
            "ts": "2026-11-27T10:00:00.200000+00:00",
            "run_id": "r1",
            "event": "skill_invocation",
            "name": "brand-voice",
        },
        {
            "ts": "2026-11-27T10:00:00.500000+00:00",
            "run_id": "r1",
            "event": "llm_call",
            "model": "gemini-3.5-flash-lite",
            "input_tokens": 100_000,
            "output_tokens": 25_000,
        },
        {
            "ts": "2026-11-27T10:00:00.600000+00:00",
            "run_id": "r1",
            "event": "tool_call",
            "name": "kb_search",
            "args": {"query": "QCVN"},
            "ok": True,
            "data": {"results": []},
            "duration_ms": 42,
        },
        {
            "ts": "2026-11-27T10:00:00.700000+00:00",
            "run_id": "r1",
            "event": "decision",
            "action": "repair",
            "attempt": 1,
        },
        {
            "ts": "2026-11-27T10:00:00.800000+00:00",
            "run_id": "r1",
            "event": "decision",
            "action": "compact",
            "input_tokens_before": 31000,
        },
        {
            "ts": "2026-11-27T10:00:00.900000+00:00",
            "run_id": "r1",
            "event": "node",
            "name": "write",
            "status": "end",
        },
        {
            "ts": "2026-11-27T10:00:01.000000+00:00",
            "run_id": "r1",
            "event": "node",
            "name": "fact_check",
            "status": "start",
        },
        {
            "ts": "2026-11-27T10:00:01.100000+00:00",
            "run_id": "r1",
            "event": "decision",
            "action": "agent_handoff",
            "from_agent": "writer",
            "to_agent": "fact_checker",
            "round": 1,
        },
        {
            "ts": "2026-11-27T10:00:01.200000+00:00",
            "run_id": "r1",
            "event": "llm_call",
            "model": "gemini-3.5-flash-lite",
            "input_tokens": 50_000,
            "output_tokens": 25_000,
        },
        {
            "ts": "2026-11-27T10:00:01.300000+00:00",
            "run_id": "r1",
            "event": "decision",
            "action": "agent_handoff",
            "from_agent": "fact_checker",
            "to_agent": "writer",
            "round": 1,
        },
        {
            "ts": "2026-11-27T10:00:01.400000+00:00",
            "run_id": "r1",
            "event": "node",
            "name": "fact_check",
            "status": "end",
        },
        {
            "ts": "2026-11-27T10:00:01.500000+00:00",
            "run_id": "r1",
            "event": "decision",
            "action": "await_approval",
            "item_id": "art-01",
        },
        {
            "ts": "2026-11-27T10:00:01.800000+00:00",
            "run_id": "r1",
            "event": "decision",
            "action": "approval",
            "item_id": "art-01",
            "decision": "approve",
        },
        {
            "ts": "2026-11-27T10:00:02.000000+00:00",
            "run_id": "r1",
            "event": "output",
            "uc": "uc09",
            "calendar": {"items": []},
        },
    ]
    s = summarize_trace(events)
    assert s["total_events"] == len(events)
    assert s["node_count"] == 2
    assert s["llm_calls"] == 2
    assert s["tool_calls"] == 1
    assert s["skill_invocations"] == 1
    assert s["handoffs"] == 2
    assert s["repairs"] == 1
    assert s["compactions"] == 1
    assert s["approvals"] == 1
    assert s["input_tokens"] == 150_000
    assert s["output_tokens"] == 50_000
    assert s["total_tokens"] == 200_000
    # 150k * $0.10/1M + 50k * $0.40/1M = 0.015 + 0.020 = 0.035
    assert s["estimated_cost_usd"] == pytest.approx(0.035)
    assert s["duration_ms"] == 2000
    assert s["status"] == "done"

    # Kiểm tra trạng thái awaiting_approval, failed, empty, và ts không phải ISO
    assert summarize_trace(events[:-2])["status"] == "awaiting_approval"
    assert summarize_trace([{"ts": "bad", "event": "error", "reason": "x"}])["status"] == "failed"
    assert summarize_trace([])["status"] == "unknown"


def test_trace_citation_lineage_links_sentence_to_tool_call():
    """DoD (Lỗi dễ bị bỏ sót số 5): kể cả khi bài qua revise_uc03, mọi citation [n]
    đều tra ngược được về sự kiện tool_call kb_search (hoặc kb_ingest) đã lấy chunk đó."""
    from agent.trace import trace_citation_lineage

    events = [
        {
            "ts": "2026-11-27T10:00:00+00:00",
            "run_id": "r-rev",
            "event": "input",
            "topic": "chống nóng",
        },
        # Vòng 1 (run_uc03): kb_search lấy chunk c1
        {
            "ts": "2026-11-27T10:00:01+00:00",
            "run_id": "r-rev",
            "event": "tool_call",
            "name": "kb_search",
            "args": {"query": "QCVN 09:2017 tiết kiệm năng lượng", "k": 5},
            "ok": True,
            "data": {
                "query": "QCVN 09:2017 tiết kiệm năng lượng",
                "count": 1,
                "results": [
                    {
                        "id": "64683be1dcdd:0",
                        "url": "https://ashui.com/qcvn-09",
                        "text": "Tuân thủ QCVN 09:2017/BXD tiết kiệm 10% - 30% năng lượng.",
                    }
                ],
            },
            "error": None,
            "duration_ms": 88,
        },
        {
            "ts": "2026-11-27T10:00:02+00:00",
            "run_id": "r-rev",
            "event": "output",
            "article": {
                "markdown": (
                    "# Bài nháp v1\n\n"
                    "Tuân thủ QCVN 09:2017/BXD tiết kiệm 10-30% năng lượng [1]."
                ),
                "citations": [
                    {
                        "n": 1,
                        "chunk_id": "64683be1dcdd:0",
                        "url": "https://ashui.com/qcvn-09",
                        "quote": "tiết kiệm 10% - 30% năng lượng",
                    }
                ],
            },
        },
        # Vòng 2 (revise_uc03): giữ citation [1] cũ từ vòng 1 và thêm chunk c2 mới
        {
            "ts": "2026-11-27T10:00:03+00:00",
            "run_id": "r-rev",
            "event": "input",
            "revise": True,
            "feedback": ["Bổ sung mức giảm nhiệt mái tôn"],
        },
        {
            "ts": "2026-11-27T10:00:04+00:00",
            "run_id": "r-rev",
            "event": "tool_call",
            "name": "kb_search",
            "args": {"query": "giảm nhiệt độ bề mặt mái tôn"},
            "ok": True,
            "data": {
                "query": "giảm nhiệt độ bề mặt mái tôn",
                "count": 1,
                "results": [
                    {
                        "id": "3f24bb69434b:0",
                        "url": "https://www.dienmayxanh.com/mai-ton",
                        "text": "Sơn chống nóng giúp giảm nhiệt độ bề mặt mái tôn từ 12 - 25°C.",
                    }
                ],
            },
            "error": None,
            "duration_ms": 64,
        },
        {
            "ts": "2026-11-27T10:00:05+00:00",
            "run_id": "r-rev",
            "event": "tool_call",
            "name": "kb_ingest",
            "args": {"url": "https://moc.gov.vn/thong-tu-15"},
            "ok": True,
            "data": {"url": "https://moc.gov.vn/thong-tu-15", "chunks": 3, "suspicious": 0},
            "error": None,
            "duration_ms": 210,
        },
        {
            "ts": "2026-11-27T10:00:06+00:00",
            "run_id": "r-rev",
            "event": "output",
            "article": {
                "markdown": (
                    "# Bài đã sửa v2\n\n"
                    "Tuân thủ QCVN 09:2017/BXD tiết kiệm 10-30% năng lượng [1]. "
                    "Sơn chống nóng giúp giảm nhiệt độ bề mặt mái tôn từ 12-25°C [2]. "
                    "Quy chuẩn được Bộ Xây dựng ban hành theo Thông tư 15 [3]."
                ),
                "citations": [
                    {
                        "n": 1,
                        "chunk_id": "64683be1dcdd:0",
                        "url": "https://ashui.com/qcvn-09",
                        "quote": "tiết kiệm 10% - 30% năng lượng",
                    },
                    {
                        "n": 2,
                        "chunk_id": "3f24bb69434b:0",
                        "url": "https://www.dienmayxanh.com/mai-ton",
                        "quote": "giảm nhiệt độ bề mặt mái tôn từ 12 - 25°C",
                    },
                    {
                        "n": 3,
                        "chunk_id": "moc:0",
                        "url": "https://moc.gov.vn/thong-tu-15",
                        "quote": "Thông tư 15",
                    },
                ],
            },
        },
    ]

    lineage = trace_citation_lineage(events)
    assert len(lineage) == 3

    # [1] giữ từ vòng viết đầu vẫn tra ngược được về kb_search vòng 1
    assert lineage[0]["n"] == 1
    assert lineage[0]["chunk_id"] == "64683be1dcdd:0"
    assert lineage[0]["verified"] is True
    assert lineage[0]["tool_name"] == "kb_search"
    assert lineage[0]["tool_ts"] == "2026-11-27T10:00:01+00:00"
    assert lineage[0]["tool_args"] == {"query": "QCVN 09:2017 tiết kiệm năng lượng", "k": 5}
    assert lineage[0]["tool_duration_ms"] == 88
    assert "[1]" in (lineage[0]["sentence"] or "")

    # [2] từ vòng revise
    assert lineage[1]["n"] == 2
    assert lineage[1]["verified"] is True
    assert lineage[1]["tool_name"] == "kb_search"
    assert lineage[1]["tool_ts"] == "2026-11-27T10:00:04+00:00"
    assert "[2]" in (lineage[1]["sentence"] or "")

    # [3] tra ngược về kb_ingest theo URL
    assert lineage[2]["n"] == 3
    assert lineage[2]["verified"] is True
    assert lineage[2]["tool_name"] == "kb_ingest"
    assert lineage[2]["tool_duration_ms"] == 210

    # Citation bịa chunk_id (kể cả trùng URL đã có ở kb_search nhưng sai chunk_id) -> verified=False
    fake_lineage = trace_citation_lineage(
        events,
        citations=[
            {
                "n": 9,
                "chunk_id": "fabricated:99",
                "url": "https://ashui.com/qcvn-09",
                "quote": "con số bịa đặt",
            }
        ],
    )
    assert len(fake_lineage) == 1
    assert fake_lineage[0]["verified"] is False
    assert fake_lineage[0]["tool_name"] is None
    assert fake_lineage[0]["tool_ts"] is None


def test_trace_citation_lineage_handles_uc02_and_uc09_outputs():
    from agent.trace import trace_citation_lineage

    # UC-02 ResearchReport
    uc02_events = [
        {
            "ts": "2026-11-27T11:00:01+00:00",
            "event": "tool_call",
            "name": "kb_search",
            "args": {"query": "QCVN"},
            "ok": True,
            "data": {
                "results": [
                    {"id": "c1:0", "url": "https://ashui.com/a", "text": "10% - 30%"}
                ]
            },
            "duration_ms": 50,
        },
        {
            "ts": "2026-11-27T11:00:02+00:00",
            "event": "output",
            "report": {
                "topic": "QCVN",
                "queries": ["QCVN"],
                "answers": [
                    {
                        "question": "Tiết kiệm bao nhiêu?",
                        "answer": "Tiết kiệm 10% - 30% năng lượng [1].",
                        "citations": [
                            {
                                "n": 1,
                                "chunk_id": "c1:0",
                                "url": "https://ashui.com/a",
                                "quote": "10% - 30%",
                            }
                        ],
                        "insufficient": False,
                    }
                ],
            },
        },
    ]
    uc02_lineage = trace_citation_lineage(uc02_events)
    assert len(uc02_lineage) == 1
    assert uc02_lineage[0]["verified"] is True
    assert uc02_lineage[0]["tool_name"] == "kb_search"

    # UC-09 đang tạm dừng ở await_approval (chưa có output uc09 cuối)
    uc09_paused = [
        {
            "ts": "2026-11-27T12:00:01+00:00",
            "event": "tool_call",
            "name": "kb_search",
            "args": {"query": "sơn chống nóng"},
            "ok": True,
            "data": {
                "results": [
                    {"id": "c9:0", "url": "https://cafeland.vn/b", "text": "giảm 15 độ"}
                ]
            },
            "duration_ms": 30,
        },
        {
            "ts": "2026-11-27T12:00:02+00:00",
            "event": "decision",
            "action": "await_approval",
            "item_id": "art-01",
            "article": {
                "markdown": "Sơn chống nóng giảm 15 độ [1].",
                "citations": [
                    {
                        "n": 1,
                        "chunk_id": "c9:0",
                        "url": "https://cafeland.vn/b",
                        "quote": "giảm 15 độ",
                    }
                ],
            },
        },
    ]
    uc09_lineage = trace_citation_lineage(uc09_paused)
    assert len(uc09_lineage) == 1
    assert uc09_lineage[0]["verified"] is True
    assert uc09_lineage[0]["chunk_id"] == "c9:0"


def test_trace_citation_lineage_rejects_fabricated_chunk_on_ingested_and_suspicious_url():
    """Review fix #1: không gán verified=True khi chunk_id bịa trùng URL đã kb_ingest/kb_search
    hoặc khi trang kb_ingest toàn bộ chunk đều bị gắn cờ suspicious."""
    from agent.trace import trace_citation_lineage

    events = [
        {
            "ts": "2026-11-27T13:00:01+00:00",
            "event": "tool_call",
            "name": "kb_ingest",
            "args": {"url": "https://ashui.com/qcvn-09"},
            "ok": True,
            "data": {"url": "https://ashui.com/qcvn-09", "chunks": 2, "suspicious": 0},
            "duration_ms": 120,
        },
        {
            "ts": "2026-11-27T13:00:02+00:00",
            "event": "tool_call",
            "name": "kb_search",
            "args": {"query": "QCVN 09"},
            "ok": True,
            "data": {
                "results": [
                    {"id": "ashui:0", "url": "https://ashui.com/qcvn-09", "text": "10% - 30%"}
                ]
            },
            "duration_ms": 40,
        },
        {
            "ts": "2026-11-27T13:00:03+00:00",
            "event": "tool_call",
            "name": "kb_ingest",
            "args": {"url": "https://trap.example/bad"},
            "ok": True,
            "data": {"url": "https://trap.example/bad", "chunks": 2, "suspicious": 2},
            "duration_ms": 90,
        },
    ]

    lineage = trace_citation_lineage(
        events,
        citations=[
            {
                "n": 1,
                "chunk_id": "fabricated:99",
                "url": "https://ashui.com/qcvn-09",
                "quote": "bịa đặt",
            },
            {
                "n": 2,
                "chunk_id": "trap:0",
                "url": "https://trap.example/bad",
                "quote": "99% người dùng",
            },
        ],
    )
    assert lineage[0]["verified"] is False
    assert lineage[0]["tool_name"] is None
    assert lineage[1]["verified"] is False
    assert lineage[1]["tool_name"] is None


def test_trace_citation_lineage_verifies_uc04_fetch_url_evidence():
    """Review fix #2: bằng chứng UC-04 lấy từ fetch_url (chunk_id=None) phải được xác minh."""
    from agent.trace import trace_citation_lineage

    events = [
        {
            "ts": "2026-11-27T14:00:01+00:00",
            "event": "tool_call",
            "name": "fetch_url",
            "args": {"url": "https://www.epa.gov/heatislands/using-cool-roofs"},
            "ok": True,
            "data": {
                "url": "https://www.epa.gov/heatislands/using-cool-roofs",
                "final_url": "https://www.epa.gov/heatislands/using-cool-roofs-reduce-heat-islands",
                "text": "Cool roofs can stay more than 50°F cooler than conventional roofs.",
            },
            "duration_ms": 310,
        },
        {
            "ts": "2026-11-27T14:00:02+00:00",
            "event": "output",
            "uc": "uc04",
            "report": {
                "claims": [
                    {
                        "claim": "Mái phản xạ nhiệt mát hơn trên 50°F.",
                        "evidence": [
                            {
                                "chunk_id": None,
                                "url": "https://www.epa.gov/heatislands/using-cool-roofs-reduce-heat-islands",
                                "quote": "stay more than 50°F cooler",
                            }
                        ],
                    }
                ]
            },
        },
    ]

    lineage = trace_citation_lineage(events)
    assert len(lineage) == 1
    assert lineage[0]["verified"] is True
    assert lineage[0]["tool_name"] == "fetch_url"
    assert lineage[0]["tool_duration_ms"] == 310

    # Không hợp thức hoá chunk_id bịa thông qua fetch_url
    bad = trace_citation_lineage(
        events,
        citations=[
            {
                "n": 2,
                "chunk_id": "fake-chunk:9",
                "url": "https://www.epa.gov/heatislands/using-cool-roofs-reduce-heat-islands",
                "quote": "stay more than 50°F cooler",
            }
        ],
    )
    assert bad[0]["verified"] is False
    assert bad[0]["tool_name"] is None

    # Kiểm chứng trực tiếp trên file trace mẫu UC-04 có sẵn trong repo
    sample_path = (
        Path(__file__).resolve().parents[1]
        / "traces"
        / "samples"
        / "uc04"
        / "live-success-5dc0f437.jsonl"
    )
    if sample_path.is_file():
        sample_events = read_records(sample_path)
        sample_lineage = trace_citation_lineage(sample_events)
        assert len(sample_lineage) >= 1
        assert all(item["verified"] is True for item in sample_lineage)



