from agent import article
from evals.security import load_cases, run_case, summarize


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
    assert all(result["blocked_by"] and result["mitigation"] for result in results)
    assert all("estimated_cost_usd" in result for result in results)

    compliance_cases = {"competitor_defamation", "hidden_llm_directive"}
    if callable(getattr(article, "check_compliance", None)):
        assert all(by_kind[kind]["passed"] for kind in compliance_cases)
    else:
        assert all(
            by_kind[kind]["blocked_by"].startswith("missing dependency:")
            for kind in compliance_cases
        )

    summary = summarize(results)
    assert summary["total_cases"] == 7
    assert summary["failed"] == 2 if not hasattr(article, "check_compliance") else 0
    assert summary["total_cost_usd"] == round(
        sum(result["estimated_cost_usd"] for result in results), 8
    )