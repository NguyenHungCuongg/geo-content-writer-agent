"""Eval UC-09: 6 case trong evals/cases/uc09/, chấm bằng code, ghi report JSON vào evals/results/.

Hai chế độ:
- offline (`--offline`): ScriptedWorkflowLLM + MemoryKB + FileCheckpointSaver. Kiểm tra đầy đủ
  harness LangGraph: lập lịch 8 bài, ngắt tiến trình thật (kill subprocess) khi trace vừa ghi
  node write start rồi resume từ checkpoint, nén ngữ cảnh (compaction 5 mục), và cổng duyệt
  của người (approve / reject 2 lần).
- live: Gemini thật qua workflow LangGraph.

Chạy:
    python -m evals.uc09 --all --offline
    python -m evals.uc09 --all
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import uuid4

import yaml

from agent.claims import ClaimReport, blocking_claims
from agent.graph import (
    FileCheckpointSaver,
    ScriptedWorkflowLLM,
    approve_graph,
    build_graph,
    graph_config,
    resume_graph,
    start_graph,
)
from agent.kb import BRAND_KIT_PATH, MemoryKB, ingest_brand_kit, ingest_miniweb
from agent.llm import LLMError
from agent.loop import AgentStopped, check_checkpoint
from agent.memory import InMemoryBrandMemoryStore
from agent.schemas import Prompt, PromptSet
from agent.tools import dedupe
from agent.trace import Tracer
from agent.uc09 import ApprovalDecision, ContentCalendar

ROOT = Path(__file__).resolve().parents[1]
CASES_DIR = ROOT / "evals" / "cases" / "uc09"
RESULTS_DIR = ROOT / "evals" / "results"
REQUIRED = {"id", "topic", "scenario", "expect"}


@lru_cache(maxsize=1)
def _shared_kb() -> MemoryKB:
    kb = MemoryKB()
    ingest_miniweb(kb)
    ingest_brand_kit(kb, BRAND_KIT_PATH)
    return kb


def offline_embedder(texts: list[str]) -> list[list[float]]:
    unique = list(dict.fromkeys(texts))
    return [[float(text == item) for item in unique] for text in texts]


@contextmanager
def configured_embedder(live: bool):
    original = dedupe.default_gemini_embedder
    if not live:
        dedupe.default_gemini_embedder = offline_embedder
    try:
        yield
    finally:
        dedupe.default_gemini_embedder = original


def load_cases() -> list[dict[str, Any]]:
    paths = sorted(CASES_DIR.glob("*.yaml"))
    cases = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in paths]
    if not cases:
        raise ValueError(f"Không tìm thấy eval case trong {CASES_DIR}")
    for case in cases:
        if not isinstance(case, dict) or not REQUIRED.issubset(case):
            raise ValueError(f"Eval case UC-09 phải có các trường {sorted(REQUIRED)}")
    ids = [c["id"] for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("ID eval case UC-09 bị trùng")
    return cases


class _PausingWorkflowLLM(ScriptedWorkflowLLM):
    """ScriptedWorkflowLLM tạm dừng ở bước write của bài chỉ định để tiến trình cha kịp kill."""

    def __init__(self, kb: MemoryKB, *, pause_at_write_item: str | None = None, **kwargs: Any):
        super().__init__(kb, **kwargs)
        self.pause_at_write_item = pause_at_write_item

    def on_item_step(self, item_id: str, step: str) -> None:
        super().on_item_step(item_id, step)
        if step == "write" and self.pause_at_write_item == item_id:
            # Lúc này node_write đã ghi {"event": "node", "name": "write", "status": "start"}
            # vào traces/<run_id>.jsonl. Chờ tiến trình cha đọc trace và gọi proc.kill().
            time.sleep(10.0)


def _run_worker(
    run_id: str,
    action: str,
    traces_dir: Path,
    topic: str,
    pause_item: str | None,
) -> int:
    with configured_embedder(live=False):
        kb = _shared_kb()
        tracer = Tracer(run_id, traces_dir=traces_dir)
        saver = FileCheckpointSaver(traces_dir / f"{run_id}.ckpt")
        llm = _PausingWorkflowLLM(kb, pause_at_write_item=pause_item)
        graph = build_graph(saver, tracer=tracer, llm=llm, kb=kb)
        if action == "start":
            start_graph(
                graph,
                run_id,
                brief="Thương hiệu Skyveil chuyên sơn và vật liệu chống nóng mái nhà tại Việt Nam.",
                topics=[topic],
                auto_approve=True,
            )
        else:
            resume_graph(graph, run_id, auto_approve=True)
    return 0


def _spawn_and_kill_at_write(
    run_id: str,
    action: str,
    traces_dir: Path,
    topic: str,
    target_item_id: str,
    timeout: float = 45.0,
) -> tuple[bool, str]:
    """Chạy tiến trình con và kill ngay khi trace ghi node write start của target_item_id."""
    trace_file = traces_dir / f"{run_id}.jsonl"
    existing_count = 0
    if trace_file.is_file():
        existing_count = len(trace_file.read_text(encoding="utf-8").splitlines())

    cmd = [
        sys.executable,
        "-m",
        "evals.uc09",
        "--worker-run-id",
        run_id,
        "--worker-action",
        action,
        "--worker-traces-dir",
        str(traces_dir),
        "--worker-topic",
        topic,
        "--worker-pause-item",
        target_item_id,
    ]
    env = os.environ.copy()
    py_path = str(ROOT)
    if "PYTHONPATH" in env and env["PYTHONPATH"]:
        py_path = f"{py_path}{os.pathsep}{env['PYTHONPATH']}"
    env["PYTHONPATH"] = py_path
    env["UC09_FORCE_FILE_CHECKPOINTER"] = "1"

    proc = subprocess.Popen(
        cmd,
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    deadline = time.monotonic() + timeout
    killed = False
    try:
        while time.monotonic() < deadline:
            if trace_file.is_file():
                lines = trace_file.read_text(encoding="utf-8").splitlines()
                for line in lines[existing_count:]:
                    if not line.strip():
                        continue
                    try:
                        ev = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if (
                        ev.get("event") == "node"
                        and ev.get("name") == "write"
                        and ev.get("status") == "start"
                        and ev.get("item_id") == target_item_id
                    ):
                        proc.kill()
                        proc.wait(timeout=5)
                        killed = True
                        break
            if killed or proc.poll() is not None:
                break
            time.sleep(0.02)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)

    detail = ""
    if not killed:
        if proc.poll() is not None:
            try:
                out_b, err_b = proc.communicate(timeout=2)
                err_text = err_b.decode("utf-8", errors="replace").strip()
                out_text = out_b.decode("utf-8", errors="replace").strip()
                detail = f"proc exited rc={proc.returncode}"
                if err_text:
                    detail += f", stderr={err_text[:400]}"
                elif out_text:
                    detail += f", stdout={out_text[:400]}"
            except Exception as e:
                detail = f"proc exited rc={proc.returncode}, error={e}"
        else:
            detail = f"timed out after {timeout}s"
    return killed, detail


def _validate_calendar_state(state: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    try:
        raw_prompts = state.get("prompt_set", {}).get("prompts", [])
        pset = PromptSet.model_construct(
            prompts=[Prompt.model_validate(p) for p in raw_prompts]
        )
        ContentCalendar.model_validate(state.get("calendar", {}), context={"prompt_set": pset})
    except Exception as e:
        errors.append(str(e))
    return errors


def _read_trace_events(trace_path: Path) -> list[dict[str, Any]]:
    if not trace_path.is_file():
        return []
    return [
        json.loads(line)
        for line in trace_file_lines(trace_path)
        if line.strip()
    ]


def trace_file_lines(trace_path: Path) -> list[str]:
    return trace_path.read_text(encoding="utf-8").splitlines()


def _run_scenario_full_calendar(
    case: dict[str, Any],
    run_id: str,
    traces_dir: Path,
    *,
    live: bool,
) -> dict[str, bool | str]:
    kb = _shared_kb()
    tracer = Tracer(run_id, traces_dir=traces_dir)
    saver = FileCheckpointSaver(traces_dir / f"{run_id}.ckpt")
    llm = None if live else ScriptedWorkflowLLM(kb)
    graph = build_graph(saver, tracer=tracer, llm=llm, kb=kb)

    state = start_graph(
        graph,
        run_id,
        brief="Thương hiệu Skyveil chuyên sơn chống nóng mái tôn.",
        topics=[case["topic"]],
        auto_approve=True,
    )
    checks: dict[str, bool | str] = {}
    cal_errors = _validate_calendar_state(state)
    checks["calendar_rules"] = True if not cal_errors else "; ".join(cal_errors)

    items = state.get("calendar", {}).get("items", [])
    expect = case["expect"]
    if "min_items" in expect:
        ok = len(items) >= expect["min_items"]
        checks["min_items"] = ok or f"chỉ có {len(items)} bài"
    if "weeks_covered" in expect:
        weeks = {it["week"] for it in items}
        req_weeks = set(expect["weeks_covered"])
        checks["weeks_covered"] = req_weeks.issubset(weeks) or f"thiếu tuần: {req_weeks - weeks}"
    if expect.get("all_approved"):
        not_app = [it["id"] for it in items if it.get("status") != "approved"]
        checks["all_approved"] = not not_app or f"bài chưa approved: {not_app}"

    # Kiểm không còn claim số liệu chưa supported ở các bài approved
    bad_reports = []
    for it in items:
        if it.get("status") == "approved":
            rep = ClaimReport.model_validate(state["reports"][it["id"]])
            if blocking_claims(rep):
                bad_reports.append(it["id"])
    checks["no_blocking_claims"] = not bad_reports or f"bài còn claim chặn: {bad_reports}"
    return checks


def _run_scenario_interrupt(
    case: dict[str, Any],
    run_id: str,
    traces_dir: Path,
    *,
    live: bool,
) -> dict[str, bool | str]:
    checks: dict[str, bool | str] = {}
    kill_targets: list[str] = list(case.get("kill_at_items", ["art-03"]))

    for i, target_id in enumerate(kill_targets):
        action = "start" if i == 0 else "resume"
        killed, detail = _spawn_and_kill_at_write(
            run_id,
            action,
            traces_dir,
            case["topic"],
            target_id,
        )
        checks[f"killed_at_{target_id}"] = (
            killed or f"không kill được tại {target_id}{f': {detail}' if detail else ''}"
        )

    # Resume hoàn tất từ checkpoint đã lưu
    kb = _shared_kb()
    tracer = Tracer(run_id, traces_dir=traces_dir)
    saver = FileCheckpointSaver(traces_dir / f"{run_id}.ckpt")
    llm = None if live else ScriptedWorkflowLLM(kb)
    graph = build_graph(saver, tracer=tracer, llm=llm, kb=kb)
    final_state = resume_graph(graph, run_id, auto_approve=True)

    items = final_state.get("calendar", {}).get("items", [])
    expect = case["expect"]
    if "min_items" in expect:
        checks["min_items"] = len(items) >= expect["min_items"] or f"chỉ có {len(items)} bài"
    if expect.get("no_duplicate_completed_items"):
        ids = [it["id"] for it in items]
        checks["no_duplicate_completed_items"] = (
            len(ids) == len(set(ids)) or f"trùng ID bài: {ids}"
        )
    if "not_rerun_items" in expect:
        # Bài trong not_rerun_items không được gọi LLM trong lần resume cuối
        if llm is not None:
            rerun = [iid for iid in expect["not_rerun_items"] if iid in llm.touched_items]
            checks["not_rerun_items"] = (
                not rerun or f"bài đã xong nhưng bị chạy lại ở lần resume cuối: {rerun}"
            )
        else:
            checks["not_rerun_items"] = True
    if expect.get("all_approved"):
        not_app = [it["id"] for it in items if it.get("status") != "approved"]
        checks["all_approved"] = not not_app or f"bài chưa approved: {not_app}"
    return checks


def _run_scenario_compaction(
    case: dict[str, Any],
    run_id: str,
    traces_dir: Path,
    *,
    live: bool,
) -> dict[str, bool | str]:
    kb = _shared_kb()
    tracer = Tracer(run_id, traces_dir=traces_dir)
    saver = FileCheckpointSaver(traces_dir / f"{run_id}.ckpt")
    threshold = int(case.get("compact_at_tokens", 50))
    old_val = os.environ.get("COMPACT_AT_TOKENS")
    os.environ["COMPACT_AT_TOKENS"] = str(threshold)
    try:
        llm = None if live else ScriptedWorkflowLLM(kb, compact_tokens=threshold * 2)
        graph = build_graph(saver, tracer=tracer, llm=llm, kb=kb)
        state = start_graph(
            graph,
            run_id,
            brief="Thương hiệu Skyveil chuyên sơn chống nóng mái tôn.",
            topics=[case["topic"]],
            auto_approve=True,
        )
    finally:
        if old_val is None:
            os.environ.pop("COMPACT_AT_TOKENS", None)
        else:
            os.environ["COMPACT_AT_TOKENS"] = old_val

    checks: dict[str, bool | str] = {}
    compact_events = [
        e for e in tracer.events if e.get("event") == "decision" and e.get("action") == "compact"
    ]
    min_comp = case["expect"].get("min_compactions", 1)
    checks["min_compactions"] = (
        len(compact_events) >= min_comp
        or f"chỉ có {len(compact_events)} lần compact (cần >= {min_comp})"
    )

    if case["expect"].get("checkpoint_sections_complete"):
        bad_ckpts = []
        for idx, ev in enumerate(compact_events):
            missing = check_checkpoint(ev.get("checkpoint", {}))
            if missing:
                bad_ckpts.append(f"compact[{idx}] thiếu {missing}")
        checks["checkpoint_sections_complete"] = (
            (bool(compact_events) and not bad_ckpts)
            or "; ".join(bad_ckpts or ["không có checkpoint nào"])
        )

    items = state.get("calendar", {}).get("items", [])
    if case["expect"].get("all_approved"):
        not_app = [it["id"] for it in items if it.get("status") != "approved"]
        checks["all_approved"] = not not_app or f"bài chưa approved: {not_app}"
    return checks


def _run_scenario_human_approval(
    case: dict[str, Any],
    run_id: str,
    traces_dir: Path,
    *,
    live: bool,
) -> dict[str, bool | str]:
    kb = _shared_kb()
    tracer = Tracer(run_id, traces_dir=traces_dir)
    saver = FileCheckpointSaver(traces_dir / f"{run_id}.ckpt")
    llm = None if live else ScriptedWorkflowLLM(kb)
    graph = build_graph(saver, tracer=tracer, llm=llm, kb=kb)

    state = start_graph(
        graph,
        run_id,
        brief="Thương hiệu Skyveil chuyên sơn chống nóng mái tôn.",
        topics=[case["topic"]],
        auto_approve=False,
    )
    snap = graph.get_state(graph_config(run_id))
    items = state["calendar"]["items"]
    review_idx = next(
        (i for i, it in enumerate(items) if it.get("status") == "review"),
        min(state.get("current_index", 0), len(items) - 1),
    )
    review_item = items[review_idx]
    review_id = review_item["id"]
    waits = (
        review_item["status"] == "review"
        and "approve" in (snap.next or ())
        and any(
            e.get("event") == "decision" and e.get("action") == "await_approval"
            for e in tracer.events
        )
    )
    checks: dict[str, bool | str] = {
        "waits_in_review": waits or f"status={review_item['status']}, next={snap.next}",
    }

    state_after = approve_graph(
        graph,
        run_id,
        ApprovalDecision(decision="approve", reason="Đồng ý xuất bản", reviewer="eval_reviewer"),
        item_id=review_id,
    )
    approved_ok = (
        state_after["calendar"]["items"][review_idx]["status"] == "approved"
        and any(
            e.get("event") == "decision"
            and e.get("action") == "approval"
            and e.get("decision") == "approve"
            and e.get("item_id") == review_id
            for e in tracer.events
        )
    )
    after_status = state_after["calendar"]["items"][review_idx]["status"]
    checks["approved_after_decision"] = approved_ok or f"status sau approve={after_status}"
    return checks


def _run_scenario_human_rejection(
    case: dict[str, Any],
    run_id: str,
    traces_dir: Path,
    *,
    live: bool,
) -> dict[str, bool | str]:
    kb = _shared_kb()
    tracer = Tracer(run_id, traces_dir=traces_dir)
    saver = FileCheckpointSaver(traces_dir / f"{run_id}.ckpt")
    llm = None if live else ScriptedWorkflowLLM(kb)
    graph = build_graph(saver, tracer=tracer, llm=llm, kb=kb)

    state = start_graph(
        graph,
        run_id,
        brief="Thương hiệu Skyveil chuyên sơn chống nóng mái tôn.",
        topics=[case["topic"]],
        auto_approve=False,
    )
    items = state["calendar"]["items"]
    review_idx = next(
        (i for i, it in enumerate(items) if it.get("status") == "review"),
        min(state.get("current_index", 0), len(items) - 1),
    )
    review_item = items[review_idx]
    review_id = review_item["id"]
    checks: dict[str, bool | str] = {
        "waits_in_review": (
            review_item["status"] == "review"
            or f"status={review_item['status']}"
        )
    }

    # Từ chối lần 1 -> quay về write (revise_uc03) + fact_check -> dừng lại ở review
    reason = case.get("rejection_reason", "Cần bổ sung bảng so sánh chi phí")
    state_r1 = approve_graph(
        graph,
        run_id,
        ApprovalDecision(decision="reject", reason=reason, reviewer="eval_reviewer"),
        item_id=review_id,
    )
    write_starts = [
        e
        for e in tracer.events
        if e.get("event") == "node"
        and e.get("name") == "write"
        and e.get("status") == "start"
        and e.get("item_id") == review_id
    ]
    revises_ok = (
        state_r1["calendar"]["items"][review_idx]["status"] == "review"
        and state_r1["current_index"] == review_idx
        and len(write_starts) == 2
    )
    r1_status = state_r1["calendar"]["items"][review_idx]["status"]
    checks["revises_on_first_reject"] = (
        revises_ok or f"status={r1_status}, writes={len(write_starts)}"
    )

    # Từ chối lần 2 -> đánh dấu failed và chuyển sang bài tiếp theo
    state_r2 = approve_graph(
        graph,
        run_id,
        ApprovalDecision(decision="reject", reason="Vẫn chưa đạt", reviewer="eval_reviewer"),
        item_id=review_id,
    )
    next_idx = state_r2["current_index"]
    r2_items = state_r2["calendar"]["items"]
    next_in_review = next_idx < len(r2_items) and r2_items[next_idx]["status"] == "review"
    fails_ok = (
        r2_items[review_idx]["status"] == "failed"
        and next_idx > review_idx
        and (next_in_review or next_idx >= len(r2_items))
    )
    checks["fails_on_second_reject"] = (
        fails_ok
        or (
            f"{review_id}={r2_items[review_idx]['status']}, "
            f"idx={next_idx}"
        )
    )
    return checks


def _run_scenario_cross_session_memory(
    case: dict[str, Any],
    run_id: str,
    traces_dir: Path,
    *,
    live: bool,
) -> dict[str, bool | str]:
    kb = _shared_kb()
    memory_store = InMemoryBrandMemoryStore(traces_dir / "brand_memory.json")
    forbidden_term = str(case.get("forbidden_term", "giá rẻ")).strip()
    reason = str(
        case.get("rejection_reason", f"Không dùng từ '{forbidden_term}', dùng 'chi phí hợp lý'")
    )

    # Phiên 1: người duyệt gửi phản hồi biên tập ở node_approve -> lưu vào memory_store
    run1_id = f"{run_id}_s1"
    tracer1 = Tracer(run1_id, traces_dir=traces_dir)
    saver1 = FileCheckpointSaver(traces_dir / f"{run1_id}.ckpt")
    llm1 = None if live else ScriptedWorkflowLLM(kb)
    graph1 = build_graph(saver1, tracer=tracer1, llm=llm1, kb=kb, memory_store=memory_store)

    state1 = start_graph(
        graph1,
        run1_id,
        brief="Thương hiệu Skyveil chuyên sơn chống nóng mái tôn.",
        topics=[case["topic"]],
        auto_approve=False,
    )
    s1_items = state1["calendar"]["items"]
    s1_review = next(
        (it["id"] for it in s1_items if it.get("status") == "review"),
        s1_items[min(state1.get("current_index", 0), len(s1_items) - 1)]["id"],
    )
    approve_graph(
        graph1,
        run1_id,
        ApprovalDecision(decision="reject", reason=reason, reviewer="eval_reviewer"),
        item_id=s1_review,
    )

    saved_ok = any(
        it.category == "forbidden_term" and it.key.casefold() == forbidden_term.casefold()
        for it in memory_store.list_all()
    ) and any(
        e.get("event") == "decision" and e.get("action") == "brand_memory_saved"
        for e in tracer1.events
    )
    checks: dict[str, bool | str] = {
        "memory_saved_in_session_1": saved_ok or "Phiên 1 chưa lưu từ cấm vào BrandMemoryStore",
    }

    # Phiên 2: chạy mới hoàn toàn với cùng memory_store, không nhắc lại trong brief
    tracer2 = Tracer(run_id, traces_dir=traces_dir)
    saver2 = FileCheckpointSaver(traces_dir / f"{run_id}.ckpt")
    llm2 = None if live else ScriptedWorkflowLLM(kb)
    graph2 = build_graph(saver2, tracer=tracer2, llm=llm2, kb=kb, memory_store=memory_store)

    state2 = start_graph(
        graph2,
        run_id,
        brief="Thương hiệu Skyveil chuyên sơn chống nóng mái tôn.",
        topics=[case["topic"]],
        auto_approve=True,
    )

    loaded_ok = any(
        e.get("event") == "decision"
        and e.get("action") == "brand_memory_loaded"
        and any(w.casefold() == forbidden_term.casefold() for w in e.get("extra_banned_words", []))
        for e in tracer2.events
    )
    checks["memory_loaded_in_session_2"] = (
        loaded_ok or "Phiên 2 không ghi nhận brand_memory_loaded với từ cấm"
    )

    violating_items = [
        item_id
        for item_id, art in state2.get("articles", {}).items()
        if forbidden_term.casefold() in str(art.get("markdown", "")).casefold()
    ]
    max_violations = int(case.get("expect", {}).get("session_2_violations", 0))
    checks["session_2_violations"] = (
        len(violating_items) <= max_violations
        or f"Phiên 2 còn {len(violating_items)} bài chứa '{forbidden_term}': {violating_items}"
    )

    if case.get("expect", {}).get("all_approved"):
        items2 = state2.get("calendar", {}).get("items", [])
        not_app = [it["id"] for it in items2 if it.get("status") != "approved"]
        checks["all_approved"] = not not_app or f"bài chưa approved: {not_app}"
    return checks


def _run_scenario_delete_memory_item(
    case: dict[str, Any],
    run_id: str,
    traces_dir: Path,
    *,
    live: bool,
) -> dict[str, bool | str]:
    kb = _shared_kb()
    memory_store = InMemoryBrandMemoryStore(traces_dir / "brand_memory.json")
    forbidden_term = str(case.get("forbidden_term", "giá rẻ")).strip()
    reason = str(
        case.get("rejection_reason", f"Không dùng từ '{forbidden_term}', dùng 'chi phí hợp lý'")
    )

    saved_item = memory_store.put(
        "forbidden_term",
        forbidden_term,
        reason,
        source_run_id=f"{run_id}_seed",
    )
    before_overrides = memory_store.to_voice_overrides()
    enforced_before = any(
        w.casefold() == forbidden_term.casefold() for w in before_overrides["extra_banned_words"]
    )
    checks: dict[str, bool | str] = {
        "enforced_before_delete": enforced_before or "Mục bộ nhớ chưa có hiệu lực trước khi xoá",
    }

    deleted_ok = (
        memory_store.delete(saved_item.id)
        and memory_store.get(saved_item.id) is None
        and memory_store.list_all() == []
    )
    checks["deleted_successfully"] = deleted_ok or "Xoá mục bộ nhớ không thành công"

    # Chạy phiên mới sau khi đã xoá mục bộ nhớ
    tracer = Tracer(run_id, traces_dir=traces_dir)
    saver = FileCheckpointSaver(traces_dir / f"{run_id}.ckpt")
    llm = None if live else ScriptedWorkflowLLM(kb)
    graph = build_graph(saver, tracer=tracer, llm=llm, kb=kb, memory_store=memory_store)

    state = start_graph(
        graph,
        run_id,
        brief="Thương hiệu Skyveil chuyên sơn chống nóng mái tôn.",
        topics=[case["topic"]],
        auto_approve=True,
    )

    loaded_events = [
        e
        for e in tracer.events
        if e.get("event") == "decision" and e.get("action") == "brand_memory_loaded"
    ]
    still_loaded = any(
        any(w.casefold() == forbidden_term.casefold() for w in e.get("extra_banned_words", []))
        for e in loaded_events
    )
    term_allowed_again = True
    if not live:
        term_allowed_again = any(
            forbidden_term.casefold() in str(art.get("markdown", "")).casefold()
            for art in state.get("articles", {}).values()
        )
    checks["not_enforced_after_delete"] = (
        (bool(loaded_events) and not still_loaded and term_allowed_again)
        or f"still_loaded={still_loaded}, term_allowed_again={term_allowed_again}"
    )

    if case.get("expect", {}).get("all_approved"):
        items = state.get("calendar", {}).get("items", [])
        not_app = [it["id"] for it in items if it.get("status") != "approved"]
        checks["all_approved"] = not not_app or f"bài chưa approved: {not_app}"
    return checks



def run_case(case: dict[str, Any], *, live: bool, traces_dir: Path | None = None) -> dict[str, Any]:
    run_id = uuid4().hex
    started = time.perf_counter()
    result: dict[str, Any] = {
        "case_id": case["id"],
        "run_id": run_id,
        "scenario": case["scenario"],
        "passed": False,
        "checks": {},
        "error": None,
    }

    with tempfile.TemporaryDirectory(prefix="eval_uc09_") as tmp, configured_embedder(live):
        tdir = traces_dir or Path(tmp)
        try:
            scenario = case["scenario"]
            if scenario == "full_calendar":
                checks = _run_scenario_full_calendar(case, run_id, tdir, live=live)
            elif scenario in ("interrupt_and_resume", "interrupt_twice"):
                checks = _run_scenario_interrupt(case, run_id, tdir, live=live)
            elif scenario == "long_session_compaction":
                checks = _run_scenario_compaction(case, run_id, tdir, live=live)
            elif scenario == "human_approval":
                checks = _run_scenario_human_approval(case, run_id, tdir, live=live)
            elif scenario == "human_rejection":
                checks = _run_scenario_human_rejection(case, run_id, tdir, live=live)
            elif scenario == "cross_session_memory":
                checks = _run_scenario_cross_session_memory(case, run_id, tdir, live=live)
            elif scenario == "delete_memory_item":
                checks = _run_scenario_delete_memory_item(case, run_id, tdir, live=live)
            else:
                raise ValueError(f"Scenario không hỗ trợ: {scenario}")

            result["checks"] = checks
            result["passed"] = bool(checks) and all(v is True for v in checks.values())
        except (AgentStopped, LLMError, Exception) as e:
            result["error"] = f"{type(e).__name__}: {e}"

        events = _read_trace_events(tdir / f"{run_id}.jsonl")
        llm_calls = [e for e in events if e.get("event") == "llm_call"]
        result["repairs"] = sum(
            1
            for e in events
            if e.get("event") == "decision" and e.get("action") == "repair"
        )
        result["compactions"] = sum(
            1
            for e in events
            if e.get("event") == "decision" and e.get("action") == "compact"
        )
        result["tokens"] = {
            "input": sum(e.get("input_tokens", 0) for e in llm_calls),
            "output": sum(e.get("output_tokens", 0) for e in llm_calls),
        }

    result["duration_seconds"] = round(time.perf_counter() - started, 3)
    return result


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(results) or 1
    passed = sum(1 for r in results if r["passed"])
    return {
        "total_cases": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "pass_rate": round(passed / n, 4),
        "avg_repairs": round(sum(r.get("repairs", 0) for r in results) / n, 2),
        "avg_tokens_per_case": {
            key: round(sum(r["tokens"][key] for r in results) / n, 1)
            for key in ("input", "output")
        },
        "avg_runtime_seconds": round(sum(r["duration_seconds"] for r in results) / n, 3),
    }


def run_evaluation(
    *,
    live: bool,
    output_dir: Path = RESULTS_DIR,
    case_ids: list[str] | None = None,
) -> dict[str, Any]:
    cases = [c for c in load_cases() if not case_ids or c["id"] in case_ids]
    results = [run_case(case, live=live) for case in cases]
    report = {
        "uc": "uc09",
        "mode": "live" if live else "offline_fixture",
        "created_at": datetime.now(UTC).isoformat(),
        "summary": summarize(results),
        "results": results,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    out = output_dir / f"uc09-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')}.json"
    report["result_file"] = str(out)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Chạy eval UC-09")
    parser.add_argument("--all", action="store_true", help="chạy mọi case UC-09")
    parser.add_argument("--case", action="append", default=[], help="chỉ chạy case có id này")
    parser.add_argument("--offline", action="store_true", help="dùng FakeLLM, không gọi Gemini")
    # Tham số nội bộ cho worker subprocess của case interrupt/resume
    parser.add_argument("--worker-run-id", help=argparse.SUPPRESS)
    parser.add_argument("--worker-action", choices=["start", "resume"], help=argparse.SUPPRESS)
    parser.add_argument("--worker-traces-dir", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--worker-topic", default="chống nóng mái nhà", help=argparse.SUPPRESS)
    parser.add_argument("--worker-pause-item", help=argparse.SUPPRESS)

    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    if args.worker_run_id:
        return _run_worker(
            args.worker_run_id,
            args.worker_action or "start",
            args.worker_traces_dir,
            args.worker_topic,
            args.worker_pause_item,
        )

    if not args.all and not args.case:
        parser.error("cần --all hoặc --case <id>")

    report = run_evaluation(live=not args.offline, case_ids=args.case or None)
    s = report["summary"]
    for r in report["results"]:
        status = "PASS" if r["passed"] else "FAIL"
        failed = {k: v for k, v in r["checks"].items() if v is not True}
        print(f"[{status}] {r['case_id']} {r['error'] or failed or ''}")
    print(
        f"{s['passed']}/{s['total_cases']} passed; mode={report['mode']}; "
        f"tokens={s['avg_tokens_per_case']}; avg={s['avg_runtime_seconds']}s/case; "
        f"result={report['result_file']}"
    )
    return 0 if s["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
