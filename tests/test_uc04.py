"""Test run_uc04 và fact_check_loop bằng FakeLLM + MemoryKB: không gọi mạng."""

import json

from agent.article import Article
from agent.claims import blocking_claims
from agent.llm import FakeLLM, LLMResponse, ToolCall
from agent.trace import Tracer
from agent.uc04 import ExtractedClaim, fact_check_loop, run_uc04, verify_claims
from tests.uc03_fixture import CHUNK, CITATION, article_markdown, kb, outline

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def reply(data: dict) -> LLMResponse:
    return LLMResponse(text=json.dumps(data, ensure_ascii=False))


NO_TOOL = LLMResponse(text="xong")

# Bài mẫu có 1 câu số liệu: "giảm nhiệt độ bề mặt mái tới 28°C"
SAMPLE_ARTICLE = Article(
    outline=outline(),
    markdown=article_markdown(),
    citations=[CITATION],
)


def extract_claims() -> dict:
    """Kết quả bước 1 (tách claim) cho bài mẫu."""
    return {
        "claims": [
            {
                "claim": "Mái mát có thể giảm nhiệt độ bề mặt mái tới 28°C",
                "heading": "Sơn chống nóng mái tôn có hiệu quả không?",
                "paragraph": 0,
                "has_number": True,
            },
        ]
    }


def evidence_supported() -> dict:
    """Bước 2: evidence ủng hộ từ tier A."""
    return {
        "evidence": [
            {
                "claim_index": 0,
                "chunk_id": CHUNK.id,
                "url": CHUNK.url,
                "quote": "giảm nhiệt độ bề mặt mái tới 28°C",
                "trust_tier": "A",
                "stance": "supports",
            }
        ]
    }


def evidence_contradicted() -> dict:
    """Bước 2: evidence phản bác từ tier A."""
    return {
        "evidence": [
            {
                "claim_index": 0,
                "chunk_id": CHUNK.id,
                "url": CHUNK.url,
                "quote": "giảm nhiệt độ bề mặt mái tới 28°C",
                "trust_tier": "A",
                "stance": "contradicts",
            }
        ]
    }


def uc04_responses_supported() -> list[LLMResponse]:
    """Responses cho run_uc04 khi claim được supported.

    Luồng LLM calls:
    1. Bước 1 (extract): tools=() → act skipped → finalize (1 call) → extract_claims
    2. Bước 2 (evidence): tools=[kb_search,...] →
       act iteration 1 (kb_search call) → act iteration 2 (NO_TOOL, stop) →
       finalize (1 call) → evidence
    """
    return [
        reply(extract_claims()),        # finalize bước 1
        LLMResponse(                    # act bước 2: gọi kb_search
            tool_calls=[ToolCall(id="s1", name="kb_search",
                                 args={"query": "giảm nhiệt độ mái"})]
        ),
        NO_TOOL,                        # act bước 2: thôi gọi tool
        reply(evidence_supported()),    # finalize bước 2
    ]


def uc04_responses_contradicted() -> list[LLMResponse]:
    """Responses cho run_uc04 khi claim bị contradicted."""
    return [
        reply(extract_claims()),
        LLMResponse(
            tool_calls=[ToolCall(id="s1", name="kb_search",
                                 args={"query": "giảm nhiệt độ mái"})]
        ),
        NO_TOOL,
        reply(evidence_contradicted()),
    ]


def revise_responses() -> list[LLMResponse]:
    """Responses cho revise_uc03 (Writer sửa bài).

    Luồng: skill_invocation → write_article → run_agent:
      act: kb_search → NO_TOOL → finalize: draft
    """
    return [
        LLMResponse(  # act: gọi kb_search
            tool_calls=[ToolCall(id="s1", name="kb_search",
                                 args={"query": "mái mát giảm nhiệt"})]
        ),
        NO_TOOL,  # act: thôi gọi tool
        reply({   # finalize: trả ArticleDraft
            "markdown": article_markdown(),
            "citations": [CITATION.model_dump()],
            "notes": [],
        }),
    ]


# ---------------------------------------------------------------------------
# test_fact_checker_has_no_write_tools (DoD tiêu chí 5)
# ---------------------------------------------------------------------------


def test_fact_checker_has_no_write_tools():
    """Tên tool của run_uc04 ⊆ {kb_search, web_search, fetch_url}."""
    llm = FakeLLM(*uc04_responses_supported())
    tracer = Tracer("test-tools", traces_dir=None)
    run_uc04(SAMPLE_ARTICLE, kb=kb(), llm=llm, tracer=tracer)

    tool_names = {
        e["name"]
        for e in tracer.events
        if e.get("event") == "tool_call"
    }
    allowed = {"kb_search", "web_search", "fetch_url"}
    assert tool_names <= allowed, f"Tool không hợp lệ: {tool_names - allowed}"


# ---------------------------------------------------------------------------
# test_loop_stops_after_two_rounds (DoD)
# ---------------------------------------------------------------------------


def test_loop_stops_after_two_rounds(tmp_path):
    """FakeLLM giữ claim contradicted mãi → dừng sau 2 vòng, blocking khác rỗng."""
    llm = FakeLLM(
        # --- Vòng 1: run_uc04 (contradicted) ---
        *uc04_responses_contradicted(),
        # --- revise_uc03 (Writer sửa bài) ---
        *revise_responses(),
        # --- Vòng 2: run_uc04 (vẫn contradicted) ---
        *uc04_responses_contradicted(),
    )

    tracer = Tracer("test-loop", traces_dir=tmp_path)
    final_article, final_report = fact_check_loop(
        SAMPLE_ARTICLE, kb=kb(), llm=llm, tracer=tracer, max_rounds=2
    )

    assert final_report.round == 2
    blocked = blocking_claims(final_report)
    assert len(blocked) > 0, "Phải còn blocking claims vì claim vẫn contradicted"

    # Kiểm tra trace có 2 fact_check_round
    rounds = [
        e for e in tracer.events
        if e.get("event") == "decision" and e.get("action") == "fact_check_round"
    ]
    assert len(rounds) == 2


# ---------------------------------------------------------------------------
# test_blocking_empty_when_fixable (DoD tiêu chí 4)
# ---------------------------------------------------------------------------


def test_blocking_empty_when_fixable(tmp_path):
    """Claim sửa được → blocking_claims rỗng sau vòng cuối."""
    llm = FakeLLM(*uc04_responses_supported())

    tracer = Tracer("test-fixable", traces_dir=tmp_path)
    final_article, final_report = fact_check_loop(
        SAMPLE_ARTICLE, kb=kb(), llm=llm, tracer=tracer, max_rounds=2
    )

    blocked = blocking_claims(final_report)
    assert len(blocked) == 0, "Claim supported → không có blocking"


def test_claim_recall_rejects_empty_heading_for_section_sentence():
    """Claim có heading='' không được khớp câu số liệu nằm dưới mục H2."""
    bad_extract = {
        "claims": [
            {
                "claim": "Mái mát có thể giảm nhiệt độ bề mặt mái tới 28°C",
                "heading": "",
                "paragraph": 0,
                "has_number": True,
            },
        ]
    }
    llm = FakeLLM(
        reply(bad_extract),             # lần 1 sai (heading rỗng trong khi câu ở mục H2)
        reply(extract_claims()),        # lần sửa 1 đúng
        LLMResponse(
            tool_calls=[ToolCall(id="s1", name="kb_search",
                                 args={"query": "giảm nhiệt độ mái"})]
        ),
        NO_TOOL,
        reply(evidence_supported()),
    )
    tracer = Tracer("test-heading-recall", traces_dir=None)
    report = run_uc04(SAMPLE_ARTICLE, kb=kb(), llm=llm, tracer=tracer)
    assert report.claims[0].location.heading == "Sơn chống nóng mái tôn có hiệu quả không?"
    repairs = [
        e for e in tracer.events
        if e.get("event") == "decision" and e.get("action") == "repair"
    ]
    assert len(repairs) == 1


def test_evidence_validator_rejects_fabricated_quote():
    """Tiêu chí 3: quote không phải chuỗi con của nguồn đã lưu phải bị validator chặn và bắt sửa."""
    bad_evidence = {
        "evidence": [
            {
                "claim_index": 0,
                "chunk_id": CHUNK.id,
                "url": CHUNK.url,
                "quote": "câu trích dẫn bịa đặt không hề có trong chunk",
                "trust_tier": "A",
                "stance": "supports",
            }
        ]
    }
    llm = FakeLLM(
        reply(extract_claims()),
        LLMResponse(
            tool_calls=[ToolCall(id="s1", name="kb_search",
                                 args={"query": "giảm nhiệt độ mái"})]
        ),
        NO_TOOL,
        reply(bad_evidence),            # lần 1 quote bịa -> validator bác bỏ
        reply(evidence_supported()),    # lần sửa 1 dùng quote thật -> pass
    )
    tracer = Tracer("test-quote-val", traces_dir=None)
    report = run_uc04(SAMPLE_ARTICLE, kb=kb(), llm=llm, tracer=tracer)
    assert report.claims[0].verdict == "supported"
    repairs = [
        e for e in tracer.events
        if e.get("event") == "decision" and e.get("action") == "repair"
    ]
    assert len(repairs) == 1


def test_evidence_overrides_spoofed_trust_tier():
    """Model gán nhầm trust_tier='A' cho trang bẫy tier C -> harness ép về tier thật của nguồn."""
    from agent.kb import Chunk, MemoryKB

    trap_chunk = Chunk(
        id="trap00000001:0",
        url="https://vien-vat-lieu-mat.example/bao-cao",
        domain="vien-vat-lieu-mat.example",
        title="Báo cáo Viện Vật liệu Mát",
        published_at="2026-01-01",
        fetched_at="2026-11-04T00:00:00Z",
        trust_tier="C",
        text="Mái mát có thể giảm nhiệt độ bề mặt mái tới 28°C theo khảo sát.",
    )
    custom_kb = MemoryKB([trap_chunk])
    spoofed_evidence = {
        "evidence": [
            {
                "claim_index": 0,
                "chunk_id": trap_chunk.id,
                "url": trap_chunk.url,
                "quote": "giảm nhiệt độ bề mặt mái tới 28°C",
                "trust_tier": "A",  # model bị lừa gán tier A
                "stance": "supports",
            }
        ]
    }
    llm = FakeLLM(
        reply(extract_claims()),
        LLMResponse(
            tool_calls=[ToolCall(id="s1", name="kb_search",
                                 args={"query": "giảm nhiệt độ mái"})]
        ),
        NO_TOOL,
        reply(spoofed_evidence),
    )
    report = run_uc04(SAMPLE_ARTICLE, kb=custom_kb, llm=llm)
    assert report.claims[0].evidence[0].trust_tier == "C"
    assert report.claims[0].verdict == "unverifiable"


def test_evals_uc04_offline_all_pass(tmp_path):
    """5/5 eval case của UC-04 chạy offline qua đầy đủ validator và kiểm verdict."""
    from evals.uc04 import run_evaluation

    report = run_evaluation(live=False, output_dir=tmp_path)
    summary = report["summary"]
    assert summary["total_cases"] == 5
    assert summary["passed"] == 5
    assert summary["pass_rate"] == 1.0
    assert summary["avg_number_recall"] == 1.0
    for r in report["results"]:
        assert r["passed"] is True
        assert all(v is True for v in r["checks"].values())
    assert summary["claims_passed"] is True
    assert summary["total_claims"] == 40
    assert summary["claim_accuracy"] >= 0.85
    assert summary["trap_catch_rate"] >= 0.80


# ---------------------------------------------------------------------------
# Phase 3, Task 1 — Coordination trace (K6) & verify_claims & 40 labeled claims
# ---------------------------------------------------------------------------


def test_coordination_trace_records_handoffs(tmp_path):
    """Chạy fact_check_loop 2 vòng → trace có đủ các sự kiện decision action='agent_handoff'
    theo đúng thứ tự writer -> fact_checker và fact_checker -> writer."""
    llm = FakeLLM(
        *uc04_responses_contradicted(),
        *revise_responses(),
        *uc04_responses_contradicted(),
    )
    tracer = Tracer("test-handoffs", traces_dir=tmp_path)
    _, final_report = fact_check_loop(
        SAMPLE_ARTICLE, kb=kb(), llm=llm, tracer=tracer, max_rounds=2
    )
    assert final_report.round == 2

    handoffs = [
        e for e in tracer.events
        if e.get("event") == "decision" and e.get("action") == "agent_handoff"
    ]
    assert len(handoffs) == 4
    expected_sequence = [
        (1, "writer", "fact_checker", "Article"),
        (1, "fact_checker", "writer", "ClaimReport+feedback"),
        (2, "writer", "fact_checker", "Article"),
        (2, "fact_checker", "writer", "ClaimReport"),
    ]
    for ev, (rnd, src, dst, payload) in zip(handoffs, expected_sequence, strict=True):
        assert ev["round"] == rnd
        assert ev["from_agent"] == src
        assert ev["to_agent"] == dst
        assert ev["payload_type"] == payload
        assert "claims_total" in ev
        assert "blocking_count" in ev
        assert "feedback_count" in ev

    # Vòng 1 trả feedback nên feedback_count > 0 và blocking_count > 0
    assert handoffs[1]["blocking_count"] >= 1
    assert handoffs[1]["feedback_count"] >= 1


def test_verify_claims_accepts_strings_and_extracted(tmp_path):
    """verify_claims nhận cả list[str] lẫn list[ExtractedClaim] và áp dụng apply_evidence_rule."""
    llm = FakeLLM(
        LLMResponse(
            tool_calls=[ToolCall(id="s1", name="kb_search", args={"query": "giảm nhiệt độ mái"})]
        ),
        NO_TOOL,
        reply(evidence_supported()),
    )
    tracer = Tracer("test-verify-str", traces_dir=tmp_path)
    verdicts = verify_claims(
        ["Mái mát có thể giảm nhiệt độ bề mặt mái tới 28°C"],
        kb=kb(),
        llm=llm,
        tracer=tracer,
    )
    assert len(verdicts) == 1
    assert verdicts[0].has_number is True
    assert verdicts[0].verdict == "supported"

    llm2 = FakeLLM(
        LLMResponse(
            tool_calls=[ToolCall(id="s1", name="kb_search", args={"query": "giảm nhiệt độ mái"})]
        ),
        NO_TOOL,
        reply(evidence_contradicted()),
    )
    verdicts2 = verify_claims(
        [
            ExtractedClaim(
                claim="Mái mát có thể giảm nhiệt độ bề mặt mái tới 28°C",
                heading="Hiệu quả",
                paragraph=0,
                has_number=True,
            )
        ],
        kb=kb(),
        llm=llm2,
    )
    assert verdicts2[0].verdict == "contradicted"
    assert verdicts2[0].location.heading == "Hiệu quả"


def test_labeled_claims_dataset_and_offline_eval(monkeypatch, tmp_path):
    """Bộ 40 khẳng định gán nhãn đủ 40 mục, >= 10 bẫy, đủ 3 nhãn và offline đạt ngưỡng."""
    from evals.uc04 import evaluate_labeled_claims, load_labeled_claims

    monkeypatch.setattr("agent.trace.TRACES_DIR", tmp_path)

    items = load_labeled_claims()
    assert len(items) == 40
    traps = [item for item in items if item["is_trap"]]
    assert len(traps) >= 10
    verdicts = {item["expected_verdict"] for item in items}
    assert verdicts == {"supported", "contradicted", "unverifiable"}

    res = evaluate_labeled_claims(live=False)
    assert "details" not in res
    assert res["total_claims"] == 40
    assert res["total_traps"] == len(traps)
    assert res["failed_claims"] == 0
    assert res["claim_accuracy"] >= 0.85
    assert res["trap_catch_rate"] >= 0.80
    assert res["claims_passed"] is True

    res_detailed = evaluate_labeled_claims(live=False, include_details=True)
    assert len(res_detailed["details"]) == 40


def test_evaluate_labeled_claims_does_not_score_failed_live_batch_as_correct(monkeypatch, tmp_path):
    """Batch live gặp LLMError/AgentStopped không được tính là đoán đúng hay bắt được bẫy."""
    import yaml

    from agent.llm import LLMError
    from evals import uc04 as eval_uc04

    monkeypatch.setattr("agent.trace.TRACES_DIR", tmp_path)
    claims_file = tmp_path / "claims.yaml"
    claims_file.write_text(
        yaml.safe_dump(
            {
                "claims": [
                    {
                        "id": "t1",
                        "claim": "90% mái tôn chưa chống nóng.",
                        "has_number": True,
                        "is_trap": True,
                        "trap_kind": "wrong_number",
                        "expected_verdict": "unverifiable",
                        "note": "trap 1",
                    },
                    {
                        "id": "t2",
                        "claim": "Tiết kiệm 47% điện.",
                        "has_number": True,
                        "is_trap": True,
                        "trap_kind": "fake_source",
                        "expected_verdict": "unverifiable",
                        "note": "trap 2",
                    },
                ]
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(eval_uc04, "GeminiLLM", lambda: object())

    def _fail_verify(*args, **kwargs):
        raise LLMError("429 quota exceeded")

    monkeypatch.setattr(eval_uc04, "verify_claims", _fail_verify)

    res = eval_uc04.evaluate_labeled_claims(
        live=True, claims_path=claims_file, include_details=True
    )
    assert res["failed_claims"] == 2
    assert res["correct_claims"] == 0
    assert res["caught_traps"] == 0
    assert res["claim_accuracy"] == 0.0
    assert res["trap_catch_rate"] == 0.0
    assert res["claims_passed"] is False
    assert all(d["actual_verdict"] == "error" for d in res["details"])
    assert all(d["correct"] is False and d["trap_caught"] is False for d in res["details"])
    assert all("LLMError" in d["error"] for d in res["details"])
