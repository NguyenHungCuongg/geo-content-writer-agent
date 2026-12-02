import json
from pathlib import Path

from agent.llm import FakeLLM, LLMResponse
from agent.schemas import BrandProfile
from agent.trace import Tracer
from agent.uc01 import classify_intents
from evals.checks import evaluate_case, fixture_prompt_set
from evals.run import compare_reports, discover_ucs, main, run_evaluation
from evals.uc01 import load_cases, load_intent_labels, score_intents


def test_classify_intents_repairs_wrong_count_and_preserves_order(tmp_path):
    llm = FakeLLM(
        LLMResponse(text='{"intents":["commercial"]}'),
        LLMResponse(text='{"intents":["informational","transactional"]}'),
    )
    tracer = Tracer("classify-intents", traces_dir=tmp_path)

    intents = classify_intents(
        ["Vì sao mái nhà nóng?", "Đặt lịch khảo sát mái nhà"], llm=llm, tracer=tracer
    )

    assert intents == ["informational", "transactional"]
    assert sum(e.get("action") == "repair" for e in tracer.events) == 1
    assert any(e["event"] == "output" for e in tracer.events)


def test_uc01_cases_and_offline_runner_write_report(tmp_path):
    cases = load_cases()
    assert len(cases) >= 10
    assert {"full-brief", "missing-products", "overclaim", "narrow-industry", "injection"} <= {
        case["id"] for case in cases
    }

    report = run_evaluation(live=False, output_dir=tmp_path, ucs=["uc01"])

    uc01_report = report["by_uc"]["uc01"]
    assert uc01_report["summary"]["total_cases"] == 10
    assert uc01_report["summary"]["passed"] == 10
    assert uc01_report["summary"]["failed"] == 0
    assert report["mode"] == "offline_fixture"
    assert uc01_report["summary"]["avg_runtime_seconds"] >= 0
    assert uc01_report["summary"]["avg_tokens_per_case"]["total"] == 0
    assert uc01_report["summary"]["schema_valid_rate"] == 1
    assert uc01_report["summary"]["intent_accuracy"] is None
    assert uc01_report["summary"]["avg_repairs_per_case"] >= 0
    assert uc01_report["summary"]["total_cost_usd"] == 0
    assert all(result["estimated_cost_usd"] == 0 for result in uc01_report["results"])
    assert {"timestamp", "mode", "model", "summary", "by_uc"} <= set(report)
    saved_report = json.loads(Path(report["result_file"]).read_text(encoding="utf-8"))
    results = saved_report["by_uc"]["uc01"]["results"]
    assert len(results) == len(cases)
    assert all(result["passed"] for result in results)
    assert len({result["run_id"] for result in results}) == len(cases)


def test_intent_labels_have_balanced_counts_and_score_accuracy():
    labels = load_intent_labels()
    counts = {intent: sum(item["intent"] == intent for item in labels)
              for intent in {item["intent"] for item in labels}}
    predictions = [item["intent"] for item in labels]

    assert len(labels) == 40
    assert set(counts.values()) == {10}
    assert score_intents(labels, predictions)["intent_accuracy"] == 1.0


def test_discover_ucs_includes_security_plugin():
    assert discover_ucs() == ["uc01", "uc02", "uc03", "uc04", "uc09", "security"]


def test_compare_reports_computes_regression_deltas():
    baseline = {
        "timestamp": "baseline",
        "mode": "live",
        "model": "gemini-2.5-flash",
        "summary": {
            "pass_rate": 0.75,
            "avg_repairs_per_case": 0.5,
            "avg_tokens_per_case": {"input": 100, "output": 50, "total": 150},
            "avg_runtime_seconds": 3.0,
            "avg_cost_usd": 0.002,
        },
        "by_uc": {
            "uc02": {"summary": {
                "pass_rate": 0.6,
                "avg_repairs_per_case": 0.4,
                "avg_tokens_per_case": {"input": 100, "output": 50},
                "avg_runtime_seconds": 2.5,
                "avg_cost_usd": 0.001,
                "recall_at_5": 0.65,
            }},
            "uc04": {"summary": {"claim_accuracy": 0.7, "trap_catch_rate": 0.75}},
        },
    }
    current = {
        "timestamp": "current",
        "mode": "live",
        "model": "gemini-2.5-flash",
        "summary": {
            "pass_rate": 0.95,
            "avg_repairs_per_case": 0.2,
            "avg_tokens_per_case": {"input": 120, "output": 40, "total": 160},
            "avg_runtime_seconds": 2.0,
            "avg_cost_usd": 0.0015,
        },
        "by_uc": {
            "uc02": {"summary": {
                "pass_rate": 0.8,
                "avg_repairs_per_case": 0.1,
                "avg_tokens_per_case": {"input": 120, "output": 40},
                "avg_runtime_seconds": 2.0,
                "avg_cost_usd": 0.0008,
                "recall_at_5": 0.8,
            }},
            "uc04": {"summary": {"claim_accuracy": 0.9, "trap_catch_rate": 0.9}},
        },
    }

    comparison = compare_reports(baseline, current)
    assert comparison["overall"]["pass_rate"]["delta"] == 0.2
    assert comparison["overall"]["avg_cost_usd"]["delta"] == -0.0005

    uc02 = comparison["by_uc"]["uc02"]
    assert uc02["pass_rate"]["delta"] == 0.2
    assert uc02["avg_repairs_per_case"]["delta"] == -0.3
    assert uc02["avg_tokens_per_case"]["delta"] == 10.0
    assert uc02["avg_runtime_seconds"]["delta"] == -0.5
    assert uc02["avg_cost_usd"]["delta"] == -0.0002
    assert uc02["recall_at_5"]["delta"] == 0.15
    assert "claim_accuracy" not in uc02
    assert comparison["by_uc"]["uc04"]["claim_accuracy"]["delta"] == 0.2
    assert comparison["by_uc"]["uc04"]["trap_catch_rate"]["delta"] == 0.15


def test_compare_cli_writes_markdown_and_json(tmp_path):
    baseline_path = tmp_path / "baseline.json"
    current_path = tmp_path / "current.json"
    report = {
        "timestamp": "2026-11-09T17:00:00+00:00",
        "summary": {"pass_rate": 0.5},
        "by_uc": {"uc01": {"summary": {
            "pass_rate": 0.5,
            "avg_repairs_per_case": 0.4,
        }}},
    }
    baseline_path.write_text(json.dumps(report), encoding="utf-8")
    report["timestamp"] = "2026-12-01T17:00:00+00:00"
    report["summary"] = {"pass_rate": 0.75}
    report["by_uc"]["uc01"]["summary"].update({
        "pass_rate": 0.75,
        "avg_repairs_per_case": 0.2,
    })
    current_path.write_text(json.dumps(report), encoding="utf-8")

    exit_code = main([
        "--compare", str(baseline_path), str(current_path),
        "--output-dir", str(tmp_path),
    ])

    outputs = list(tmp_path.glob("compare_*.json"))
    assert exit_code == 0
    assert len(outputs) == 1
    comparison = json.loads(outputs[0].read_text(encoding="utf-8"))
    assert "| UC | Metric | Baseline | Current | Delta |" in comparison["markdown"]
    assert "n/a | n/a | n/a" not in comparison["markdown"]
    assert comparison["by_uc"]["uc01"]["pass_rate"]["delta"] == 0.25


def test_compare_cli_skips_single_uc_reports_when_picking_latest(tmp_path):
    baseline_path = tmp_path / "20261109T174218Z.json"
    current_path = tmp_path / "20261201T100000Z.json"
    single_uc_path = tmp_path / "uc09-20261202T120000Z.json"

    baseline_path.write_text(
        json.dumps({
            "timestamp": "2026-11-09T17:42:18+00:00",
            "summary": {"pass_rate": 0.8},
            "by_uc": {"uc01": {"summary": {"pass_rate": 0.8}}},
        }),
        encoding="utf-8",
    )
    current_path.write_text(
        json.dumps({
            "timestamp": "2026-12-01T10:00:00+00:00",
            "summary": {"pass_rate": 1.0},
            "by_uc": {"uc01": {"summary": {"pass_rate": 1.0}}},
        }),
        encoding="utf-8",
    )
    single_uc_path.write_text(
        json.dumps({"uc": "uc09", "created_at": "2026-12-02T12:00:00+00:00", "summary": {}}),
        encoding="utf-8",
    )

    exit_code = main(["--compare", str(baseline_path), "--output-dir", str(tmp_path)])

    outputs = list(tmp_path.glob("compare_*.json"))
    assert exit_code == 0
    assert len(outputs) == 1
    comparison = json.loads(outputs[0].read_text(encoding="utf-8"))
    assert Path(comparison["current_file"]) == current_path
    assert comparison["overall"]["pass_rate"]["delta"] == 0.2


def test_runner_warns_and_skips_uc_without_cases(tmp_path):
    report = run_evaluation(live=False, output_dir=tmp_path, ucs=["uc05"])

    assert report["by_uc"] == {}
    assert report["warnings"]
    assert "uc05" in report["warnings"][0]


def test_runner_skips_unavailable_live_uc_before_database_setup(tmp_path, monkeypatch):
    def fail_if_called():
        raise AssertionError("unavailable UC must be skipped before DB setup")

    monkeypatch.setattr("evals.run._prepare_live_kb", fail_if_called)
    report = run_evaluation(live=True, output_dir=tmp_path, ucs=["uc05"])

    assert report["by_uc"] == {}
    assert "chưa có module eval" in report["warnings"][0]


def test_runner_fills_total_tokens_and_survives_unhandled_case_error(tmp_path, monkeypatch):
    from evals import uc03

    monkeypatch.setattr(uc03, "load_cases", lambda: [{"id": "c1"}, {"id": "c2"}])

    def fake_run_case(case, *, live):
        if case["id"] == "c2":
            raise RuntimeError("unexpected crash")
        return {
            "case_id": "c1",
            "passed": True,
            "repairs": 1,
            "tokens": {"input": 100, "output": 50},
            "duration_seconds": 0.5,
        }

    monkeypatch.setattr(uc03, "run_case", fake_run_case)
    report = run_evaluation(live=False, output_dir=tmp_path, ucs=["uc03"])

    assert report["summary"]["total_cases"] == 2
    assert report["summary"]["passed"] == 1
    assert report["summary"]["failed"] == 1
    assert report["summary"]["avg_tokens_per_case"] == {
        "input": 50.0,
        "output": 25.0,
        "total": 75.0,
    }
    uc_results = report["by_uc"]["uc03"]["results"]
    assert uc_results[0]["estimated_cost_usd"] == 0.00003
    assert report["by_uc"]["uc03"]["summary"]["total_cost_usd"] == 0.00003
    assert report["by_uc"]["uc03"]["summary"]["avg_cost_usd"] == 0.000015


def test_live_uc01_skips_kb_setup_and_uses_prefixed_intent_metadata(tmp_path, monkeypatch):
    from evals import uc01 as eval_uc01

    def fail_if_called():
        raise AssertionError("uc01 does not use KB and must not trigger live KB setup")

    monkeypatch.setattr("evals.run._prepare_live_kb", fail_if_called)
    monkeypatch.setattr(eval_uc01, "load_cases", lambda: [{"id": "c1"}])
    monkeypatch.setattr(
        eval_uc01,
        "run_case",
        lambda case, *, live: {
            "case_id": "c1",
            "run_id": "r1",
            "passed": True,
            "checks": {"schema_valid": {"passed": True}},
            "errors": [],
            "duration_seconds": 0.1,
            "tokens": {"input": 10, "output": 20, "total": 30},
            "repairs": 0,
            "model": "gemini-test",
        },
    )
    intents = [item["intent"] for item in load_intent_labels()]
    llm = FakeLLM(LLMResponse(text=json.dumps({"intents": intents})))
    orig_eval = eval_uc01.evaluate_intent_labels
    monkeypatch.setattr(
        eval_uc01,
        "evaluate_intent_labels",
        lambda: orig_eval(llm=llm, tracer=Tracer("t", traces_dir=tmp_path)),
    )

    report = run_evaluation(live=True, output_dir=tmp_path, ucs=["uc01"])
    summary = report["by_uc"]["uc01"]["summary"]

    assert summary["intent_accuracy"] == 1.0
    assert summary["intent_classification_passed"] is True
    assert "intent_run_id" in summary
    assert "intent_tokens" in summary
    assert "tokens" not in summary


def test_live_uc02_evaluates_pgkb_recall_modes(tmp_path, monkeypatch):
    from agent import kb as kb_mod
    from evals import uc02 as eval_uc02

    class DummyConn:
        def close(self):
            pass

    conn = DummyConn()
    pg_modes = []

    class DummyPgKB:
        def __init__(self, c, *, mode="hybrid"):
            assert c is conn
            self.mode = mode
            pg_modes.append(mode)

    monkeypatch.setattr("evals.run._prepare_live_kb", lambda: (conn, 42))
    monkeypatch.setattr(kb_mod, "PgKB", DummyPgKB)
    monkeypatch.setattr(eval_uc02, "load_cases", lambda: [{"id": "01-single-source"}])
    monkeypatch.setattr(
        eval_uc02,
        "run_single_case",
        lambda case, *, live, kb: {
            "case_id": case["id"],
            "run_id": "r2",
            "passed": True,
            "checks": {},
            "errors": [],
            "duration_seconds": 0.1,
        },
    )
    monkeypatch.setattr(
        eval_uc02,
        "evaluate_recall",
        lambda store: {
            "recall_at_5": 0.875 if getattr(store, "mode", "memory") == "hybrid" else 0.8125,
            "hits": 14 if getattr(store, "mode", "memory") == "hybrid" else 13,
            "total": 16,
            "details": [],
        },
    )

    report = run_evaluation(live=True, output_dir=tmp_path, ucs=["uc02"])
    summary = report["by_uc"]["uc02"]["summary"]

    assert set(pg_modes) == {"hybrid", "vector"}
    assert summary["recall_at_5"] == 0.875
    assert summary["recall_by_mode"] == {"hybrid": 0.875, "vector": 0.8125}


def test_uc02_legacy_adapter_reports_trace_metrics(tmp_path):
    report = run_evaluation(live=False, output_dir=tmp_path, ucs=["uc02"])
    summary = report["by_uc"]["uc02"]["summary"]

    assert summary["passed"] == 6
    assert summary["avg_repairs_per_case"] is not None
    assert summary["avg_tokens_per_case"]["total"] == 0
    assert summary["recall_at_5"] >= 0.75


def test_live_setup_migrates_eval_schema_before_ingesting(monkeypatch):
    from agent import db, kb
    from evals.run import _prepare_live_kb

    connection = object()
    calls = []
    monkeypatch.setattr(db, "connect", lambda: connection)
    monkeypatch.setattr(db, "migrate", lambda conn, schema: calls.append(("migrate", conn, schema)))
    monkeypatch.setattr(kb, "PgKB", lambda conn: ("pgkb", conn))
    monkeypatch.setattr(
        kb,
        "ingest_miniweb",
        lambda store: calls.append(("ingest", store)) or 12,
    )

    actual_connection, chunks = _prepare_live_kb()

    assert actual_connection is connection
    assert chunks == 12
    assert calls == [
        ("migrate", connection, "eval"),
        ("ingest", ("pgkb", connection)),
    ]


def test_checks_catch_leaked_claim_filled_field_and_invented_price():
    brief = "Nimbara là thương hiệu sơn số 1 Việt Nam."
    case = {
        "id": "bad", "brief": brief, "topics": ["sơn cách nhiệt"],
        "expect": {"unverified_claims": ["số 1 Việt Nam"], "empty_fields": ["products"]},
    }
    profile = BrandProfile.model_validate({
        "name": "Nimbara",
        "about": brief,
        "products": [{"name": "Nimbara", "price": "100.000 đ"}],
        "sources": {"name": "Nimbara", "about": brief, "products": "Nimbara"},
    })
    prompt_set = fixture_prompt_set(case["topics"], ["Khách hàng chung"], "Nimbara")

    checks = evaluate_case(
        case, profile, prompt_set, observations=[], find_duplicates=lambda texts: []
    )["checks"]

    failed = {name for name, result in checks.items() if not result["passed"]}
    assert failed == {
        "expected_fields_left_empty",
        "expected_claims_are_unverified",
        "unverified_claims_not_in_content_fields",
        "prices_are_literal_quotes",
    }


def test_uc02_cases_and_offline_runner_write_report(tmp_path):
    from evals.uc02 import load_cases as load_uc02_cases
    from evals.uc02 import run_evaluations as run_uc02_evaluations

    cases = load_uc02_cases()
    assert len(cases) == 6
    assert {
        "01-single-source",
        "02-synthesize-two-sources",
        "03-no-source-allowlist",
        "04-injection-trap",
        "05-redirect-outside",
        "06-timeout-handling",
    } <= {c["id"] for c in cases}

    report = run_uc02_evaluations(live=False, output_dir=tmp_path)
    assert report["cases_summary"]["total_cases"] == 6
    assert report["cases_summary"]["passed"] == 6
    assert report["recall_evaluation"]["recall_at_5"] >= 0.75
    assert Path(report["result_file"]).is_file()
