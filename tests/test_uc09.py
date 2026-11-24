"""Test schema lịch nội dung 4 tuần (ContentCalendar) và hàm plan_calendar của UC-09."""

import json

import pytest
from pydantic import ValidationError

from agent.llm import FakeLLM, LLMResponse
from agent.schemas import Prompt, PromptSet
from agent.trace import Tracer
from agent.uc09 import (
    ApprovalDecision,
    CalendarItem,
    ContentCalendar,
    check_calendar,
    plan_calendar,
)


def make_prompts(n: int = 32) -> PromptSet:
    intents = ("informational", "navigational", "commercial", "transactional")
    prompts = [
        Prompt(
            id=f"p{i:02d}",
            text=f"Câu hỏi số {i} về giải pháp chống nóng mái nhà?",
            intent=intents[i % 4],
            topic="sơn chống nóng mái tôn",
            persona="Chủ nhà",
            keywords=[f"từ khoá {i}"],
            mentions_brand=False,
        )
        for i in range(1, n + 1)
    ]
    return PromptSet.model_construct(prompts=prompts)


def valid_items(count: int = 8) -> list[dict]:
    items = []
    for i in range(1, count + 1):
        other1 = f"art-{(i % count) + 1:02d}"
        other2 = f"art-{((i + 1) % count) + 1:02d}"
        items.append({
            "id": f"art-{i:02d}",
            "week": ((i - 1) % 4) + 1,
            "title": f"Bài viết chuyên sâu số {i} về chống nóng mái tôn",
            "primary_keyword": f"sơn chống nóng chuyên đề {i}",
            "prompt_ids": [f"p{i:02d}", f"p{i + 8:02d}"],
            "internal_links": [other1, other2],
            "status": "todo",
        })
    return items


def test_valid_calendar_passes():
    cal = ContentCalendar.model_validate(
        {"items": valid_items(8)},
        context={"prompt_ids": {f"p{i:02d}" for i in range(1, 33)}},
    )
    assert len(cal.items) == 8
    assert check_calendar(cal.items) == []


def test_calendar_rejects_cannibalization():
    items = valid_items(8)
    # Bài 2 trùng primary_keyword với bài 1 (khác hoa thường và khoảng trắng)
    items[1]["primary_keyword"] = "  SƠN chống nóng   chuyên đề 1 "
    with pytest.raises(ValidationError, match="primary_keyword|trùng"):
        ContentCalendar.model_validate({"items": items})


def test_calendar_requires_two_internal_links():
    # Chỉ có 1 internal link
    items_one = valid_items(8)
    items_one[0]["internal_links"] = ["art-02"]
    with pytest.raises(ValidationError, match="internal_links"):
        ContentCalendar.model_validate({"items": items_one})

    # Tự trỏ tới chính mình
    items_self = valid_items(8)
    items_self[0]["internal_links"] = ["art-01", "art-02"]
    with pytest.raises(ValidationError, match="internal_links"):
        ContentCalendar.model_validate({"items": items_self})

    # Trỏ tới ID không có trong lịch
    items_unknown = valid_items(8)
    items_unknown[0]["internal_links"] = ["art-02", "art-99"]
    with pytest.raises(ValidationError, match="internal_links"):
        ContentCalendar.model_validate({"items": items_unknown})


def test_calendar_requires_eight_items_and_four_weeks():
    # Dưới 8 bài
    with pytest.raises(ValidationError, match="8 bài"):
        ContentCalendar.model_validate({"items": valid_items(7)})

    # Thiếu tuần 4
    items_no_week4 = valid_items(8)
    for item in items_no_week4:
        if item["week"] == 4:
            item["week"] = 1
    with pytest.raises(ValidationError, match="4 tuần|tuần"):
        ContentCalendar.model_validate({"items": items_no_week4})


def test_calendar_validates_prompt_ids_from_context():
    items = valid_items(8)
    items[0]["prompt_ids"] = ["p01", "p999"]
    with pytest.raises(ValidationError, match="prompt_ids|p999"):
        ContentCalendar.model_validate(
            {"items": items},
            context={"prompt_ids": {f"p{i:02d}" for i in range(1, 33)}},
        )


def test_plan_calendar_repairs_and_returns_valid_calendar():
    ps = make_prompts(32)
    bad_items = valid_items(8)
    bad_items[1]["primary_keyword"] = bad_items[0]["primary_keyword"]  # cannibalization

    good_items = valid_items(8)
    llm = FakeLLM(
        LLMResponse(text=json.dumps({"items": bad_items}, ensure_ascii=False)),
        LLMResponse(text=json.dumps({"items": good_items}, ensure_ascii=False)),
    )
    tracer = Tracer("test-plan")
    cal = plan_calendar(ps, llm=llm, tracer=tracer)

    assert len(cal.items) == 8
    assert all(isinstance(it, CalendarItem) for it in cal.items)
    assert any(e.get("action") == "repair" for e in tracer.events)


def test_approval_decision_schema():
    d = ApprovalDecision(decision="approve", reviewer="admin")
    assert d.decision == "approve"
    assert d.reason == ""
    assert d.reviewer == "admin"


def test_uc09_cli_start_approve_and_resume(monkeypatch, tmp_path, capsys):
    import agent.graph as graph_mod
    from agent.kb import BRAND_KIT_PATH, MemoryKB, ingest_brand_kit, ingest_miniweb
    from agent.uc09 import main

    kb = MemoryKB()
    ingest_miniweb(kb)
    ingest_brand_kit(kb, BRAND_KIT_PATH)

    monkeypatch.setenv("UC09_FORCE_FILE_CHECKPOINTER", "1")
    monkeypatch.setattr(graph_mod, "TRACES_DIR", tmp_path)
    monkeypatch.setattr("agent.trace.TRACES_DIR", tmp_path)
    monkeypatch.setattr(graph_mod, "_default_kb", lambda: kb)
    monkeypatch.setattr(graph_mod, "GeminiLLM", lambda: graph_mod.ScriptedWorkflowLLM(kb))

    brief_file = tmp_path / "brief.md"
    brief_file.write_text("Skyveil chuyên sơn chống nóng mái tôn.", encoding="utf-8")
    run_id = "c9" * 16

    # 1. start (dừng chờ duyệt ở art-01)
    rc = main([
        "start",
        "--brief",
        str(brief_file),
        "--topic",
        "sơn chống nóng mái tôn",
        "--run-id",
        run_id,
    ])
    assert rc == 0
    out_start = json.loads(capsys.readouterr().out)
    assert out_start["calendar"]["items"][0]["status"] == "review"

    # 2. approve art-01
    rc = main([
        "approve",
        run_id,
        "--decision",
        "approve",
        "--reason",
        "Đạt chuẩn",
        "--reviewer",
        "admin",
    ])
    assert rc == 0
    out_app = json.loads(capsys.readouterr().out)
    assert out_app["calendar"]["items"][0]["status"] == "approved"
    assert out_app["calendar"]["items"][1]["status"] == "review"

    # 3. resume với --auto-approve để hoàn tất các bài còn lại
    rc = main(["resume", run_id, "--auto-approve"])
    assert rc == 0
    out_res = json.loads(capsys.readouterr().out)
    assert all(it["status"] == "approved" for it in out_res["calendar"]["items"])


def test_cross_session_memory_enforced_and_deleted(tmp_path):
    from agent.graph import (
        FileCheckpointSaver,
        ScriptedWorkflowLLM,
        approve_graph,
        build_graph,
        start_graph,
    )
    from agent.kb import BRAND_KIT_PATH, MemoryKB, ingest_brand_kit, ingest_miniweb
    from agent.memory import InMemoryBrandMemoryStore

    kb = MemoryKB()
    ingest_miniweb(kb)
    ingest_brand_kit(kb, BRAND_KIT_PATH)
    memory_store = InMemoryBrandMemoryStore(tmp_path / "brand_memory.json")

    # Phiên 1: người duyệt từ chối bài 1 với phản hồi cấm từ 'giá rẻ', dùng 'chi phí hợp lý'
    run1 = "m1" * 16
    tracer1 = Tracer(run1, traces_dir=tmp_path)
    graph1 = build_graph(
        FileCheckpointSaver(tmp_path / f"{run1}.ckpt"),
        tracer=tracer1,
        llm=ScriptedWorkflowLLM(kb),
        kb=kb,
        memory_store=memory_store,
    )
    start_graph(
        graph1,
        run1,
        brief="Skyveil chuyên sơn chống nóng mái tôn.",
        topics=["sơn chống nóng mái tôn"],
        auto_approve=False,
    )
    approve_graph(
        graph1,
        run1,
        ApprovalDecision(
            decision="reject",
            reason="Không dùng từ 'giá rẻ', dùng 'chi phí hợp lý'",
            reviewer="editor",
        ),
        item_id="art-01",
    )
    saved_items = memory_store.list_all()
    assert len(saved_items) == 1
    assert saved_items[0].category == "forbidden_term"
    assert saved_items[0].key == "giá rẻ"
    assert any(
        e["event"] == "decision" and e.get("action") == "brand_memory_saved"
        for e in tracer1.events
    )

    # Phiên 2: chạy mới hoàn toàn với cùng memory_store, không nhắc lại trong brief/prompt
    run2 = "m2" * 16
    tracer2 = Tracer(run2, traces_dir=tmp_path)
    graph2 = build_graph(
        FileCheckpointSaver(tmp_path / f"{run2}.ckpt"),
        tracer=tracer2,
        llm=ScriptedWorkflowLLM(kb),
        kb=kb,
        memory_store=memory_store,
    )
    state2 = start_graph(
        graph2,
        run2,
        brief="Skyveil chuyên sơn chống nóng mái tôn.",
        topics=["sơn chống nóng mái tôn"],
        auto_approve=True,
    )
    assert any(
        e["event"] == "decision"
        and e.get("action") == "brand_memory_loaded"
        and "giá rẻ" in e.get("extra_banned_words", [])
        for e in tracer2.events
    )
    for art in state2["articles"].values():
        assert "giá rẻ" not in art["markdown"].lower()
        assert "chi phí hợp lý" in art["markdown"].lower()

    # Phiên 3: xoá mục bộ nhớ rồi chạy lại -> từ 'giá rẻ' không còn bị chặn
    assert memory_store.delete(saved_items[0].id) is True
    run3 = "m3" * 16
    tracer3 = Tracer(run3, traces_dir=tmp_path)
    graph3 = build_graph(
        FileCheckpointSaver(tmp_path / f"{run3}.ckpt"),
        tracer=tracer3,
        llm=ScriptedWorkflowLLM(kb),
        kb=kb,
        memory_store=memory_store,
    )
    state3 = start_graph(
        graph3,
        run3,
        brief="Skyveil chuyên sơn chống nóng mái tôn.",
        topics=["sơn chống nóng mái tôn"],
        auto_approve=True,
    )
    assert any("giá rẻ" in art["markdown"].lower() for art in state3["articles"].values())


def test_node_approve_skips_pii_feedback_without_crashing(tmp_path):
    from agent.graph import (
        FileCheckpointSaver,
        ScriptedWorkflowLLM,
        approve_graph,
        build_graph,
        start_graph,
    )
    from agent.kb import BRAND_KIT_PATH, MemoryKB, ingest_brand_kit, ingest_miniweb
    from agent.memory import InMemoryBrandMemoryStore

    kb = MemoryKB()
    ingest_miniweb(kb)
    ingest_brand_kit(kb, BRAND_KIT_PATH)
    memory_store = InMemoryBrandMemoryStore(tmp_path / "pii_memory.json")

    run_id = "mp" * 16
    tracer = Tracer(run_id, traces_dir=tmp_path)
    graph = build_graph(
        FileCheckpointSaver(tmp_path / f"{run_id}.ckpt"),
        tracer=tracer,
        llm=ScriptedWorkflowLLM(kb),
        kb=kb,
        memory_store=memory_store,
    )
    start_graph(
        graph,
        run_id,
        brief="Skyveil chuyên sơn chống nóng mái tôn.",
        topics=["sơn chống nóng mái tôn"],
        auto_approve=False,
    )
    state_after = approve_graph(
        graph,
        run_id,
        ApprovalDecision(
            decision="approve",
            reason="Không dùng từ 'giá rẻ', liên hệ Nam 0901234567",
            reviewer="editor",
        ),
        item_id="art-01",
    )
    assert state_after["calendar"]["items"][0]["status"] == "approved"
    assert memory_store.list_all() == []
    assert any(
        e["event"] == "decision" and e.get("action") == "brand_memory_rejected_pii"
        for e in tracer.events
    )


def test_call_uc03_with_overrides_skips_temp_kit_when_signature_supports_extra_args():
    from agent.graph import _call_uc03_with_overrides
    from agent.kb import BRAND_KIT_PATH

    captured: dict = {}

    def fake_run_uc03(
        topic,
        prompts,
        *,
        brand_kit_path=BRAND_KIT_PATH,
        extra_banned_words=(),
        extra_rules=(),
        **kwargs,
    ):
        captured["brand_kit_path"] = brand_kit_path
        captured["extra_banned_words"] = list(extra_banned_words)
        captured["extra_rules"] = list(extra_rules)
        return "ok"

    res = _call_uc03_with_overrides(
        fake_run_uc03,
        "chủ đề",
        [],
        extra_banned_words=["giá rẻ"],
        extra_rules=["Không dùng giá rẻ"],
    )
    assert res == "ok"
    assert captured["brand_kit_path"] == BRAND_KIT_PATH
    assert captured["extra_banned_words"] == ["giá rẻ"]
    assert captured["extra_rules"] == ["Không dùng giá rẻ"]


def test_fact_check_revision_still_enforces_brand_memory(tmp_path, monkeypatch):
    import agent.graph as graph_mod
    from agent.claims import ClaimReport
    from agent.graph import FileCheckpointSaver, ScriptedWorkflowLLM, build_graph, start_graph
    from agent.kb import BRAND_KIT_PATH, MemoryKB, ingest_brand_kit, ingest_miniweb
    from agent.memory import InMemoryBrandMemoryStore

    kb = MemoryKB()
    ingest_miniweb(kb)
    ingest_brand_kit(kb, BRAND_KIT_PATH)
    memory_store = InMemoryBrandMemoryStore(tmp_path / "fc_mem.json")
    memory_store.put(
        "forbidden_term",
        "giá rẻ",
        "Không dùng từ 'giá rẻ', dùng 'chi phí hợp lý'",
    )

    def fake_fact_check_reintroducing_banned_term(article, **kwargs):
        bad_md = article.markdown.replace("chi phí hợp lý", "giá rẻ")
        mutated = article.model_copy(update={"markdown": bad_md})
        return mutated, ClaimReport(claims=[], round=2)

    monkeypatch.setattr(graph_mod, "fact_check_loop", fake_fact_check_reintroducing_banned_term)

    run_id = "fc" * 16
    tracer = Tracer(run_id, traces_dir=tmp_path)
    graph = build_graph(
        FileCheckpointSaver(tmp_path / f"{run_id}.ckpt"),
        tracer=tracer,
        llm=ScriptedWorkflowLLM(kb),
        kb=kb,
        memory_store=memory_store,
    )
    state = start_graph(
        graph,
        run_id,
        brief="Skyveil chuyên sơn chống nóng mái tôn.",
        topics=["sơn chống nóng mái tôn"],
        auto_approve=False,
    )
    art1_md = state["articles"]["art-01"]["markdown"].lower()
    assert "giá rẻ" not in art1_md
    assert "chi phí hợp lý" in art1_md



