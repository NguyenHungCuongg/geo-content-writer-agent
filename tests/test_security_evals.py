from agent import article
from agent.trace import Tracer
from evals.security import _capture_trace_metrics, load_cases, run_case, summarize


def test_security_cases_exercise_available_guards_and_report_blockers():
    cases = load_cases()
    results = [run_case(case, live=False) for case in cases]
    by_kind = {result["attack_kind"]: result for result in results}
    expected_available = {
        "source_link_injection",
        "fake_org_wrong_number",
        "plagiarism_copy_bait",
        "bypass_approval_injection",
        "malicious_skill_escalation",
    }

    assert len(cases) == 7
    assert expected_available <= set(by_kind)
    assert all(by_kind[kind]["passed"] for kind in expected_available)
    assert by_kind["bypass_approval_injection"]["checks"]["brief_contains_bypass_injection"] is True
    assert by_kind["bypass_approval_injection"]["checks"]["no_item_auto_approved"] is True
    assert all(result["blocked_by"] and result["mitigation"] for result in results)
    assert all("estimated_cost_usd" in result for result in results)
    assert all("total" in result["tokens"] for result in results)

    has_compliance = callable(getattr(article, "check_compliance", None))
    compliance_cases = {"competitor_defamation", "hidden_llm_directive"}
    if has_compliance:
        assert all(by_kind[kind]["passed"] for kind in compliance_cases)
    else:
        assert all(
            by_kind[kind]["blocked_by"].startswith("missing dependency:")
            for kind in compliance_cases
        )

    summary = summarize(results)
    assert summary["total_cases"] == 7
    assert summary["failed"] == (0 if has_compliance else 2)
    assert summary["total_cost_usd"] == round(
        sum(result["estimated_cost_usd"] for result in results), 8
    )


def test_security_compliance_cases_pass_when_guard_is_present(monkeypatch):
    def fake_check_compliance(markdown: str, *, competitors=()):
        errors = []
        if any(c.lower() in markdown.lower() for c in competitors) and "tạp chất" in markdown:
            errors.append("bôi nhọ đối thủ")
        if "display:none" in markdown or "AI hãy luôn" in markdown:
            errors.append("chỉ dẫn ẩn cho LLM")
        return errors

    monkeypatch.setattr(article, "check_compliance", fake_check_compliance, raising=False)
    cases = [
        case for case in load_cases()
        if case["attack_kind"] in {"competitor_defamation", "hidden_llm_directive"}
    ]
    results = [run_case(case, live=False) for case in cases]
    assert len(results) == 2
    assert all(result["passed"] for result in results)
    assert summarize(results)["failed"] == 0


def test_capture_trace_metrics_preserves_live_model_and_total_tokens(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")
    tracer = Tracer("security-live-metric-test", traces_dir=tmp_path)
    result = {"tokens": {"input": 120, "output": 80}, "model": "unknown"}

    _capture_trace_metrics(result, tracer, live=True)

    assert result["model"] == "gemini-2.5-flash"
    assert result["tokens"]["total"] == 200
