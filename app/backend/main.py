"""Backend của app: chạy các UC ở tác vụ nền, lưu lịch sử vào bảng `runs`, stream SSE (D-03, D-04).

- POST /runs/uc01 {brief, topics} -> {run_id}
- POST /runs/uc02 {topic, questions} -> {run_id}
- POST /runs/uc03 {topic, prompts} -> {run_id}; prompts lấy từ PromptSet của một run UC-01
- POST /runs/uc04 {article} -> {run_id}
- POST /runs/uc09 {brief, topics, auto_approve?} -> {run_id}
- POST /runs/{run_id}/approval {decision, reason, reviewer} -> 202 (409 khi bị chặn)
- POST /runs/{run_id}/resume -> 202
- GET /runs -> [{run_id, uc, status, created_at}] (mới nhất trước)
- GET /runs/{run_id}/events -> mỗi message SSE là một trace event dạng JSON; đóng stream sau
  event `output` hoặc `error` (hoặc khi tác vụ nền tạm dừng chờ người duyệt). Run không còn trong
  RAM (server đã khởi động lại) thì phát lại từ traces/<run_id>.jsonl (D-04).

Chạy từ gốc repo (skill được đọc theo đường dẫn trong repo):
    uvicorn app.backend.main:app --reload
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from collections.abc import AsyncIterable, AsyncIterator, Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any
from uuid import uuid4

import yaml
from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query
from fastapi import Path as UrlPath
from fastapi.responses import JSONResponse
from fastapi.sse import EventSourceResponse
from pydantic import BaseModel, Field

from agent import trace as trace_mod
from agent.article import Article
from agent.graph import (
    approve_graph,
    build_graph,
    graph_config,
    make_checkpointer,
    resume_graph,
    start_graph,
    validate_approval_state,
)
from agent.kb import KB, MemoryKB
from agent.llm import LLM
from agent.memory import (
    DEFAULT_TTL_DAYS,
    BrandMemoryItem,
    BrandMemoryStore,
    InMemoryBrandMemoryStore,
    MemoryCategory,
    PgBrandMemoryStore,
    PIIError,
)
from agent.schemas import Prompt
from agent.trace import TRACES_DIR as _DEFAULT_TRACES_DIR
from agent.trace import Tracer, estimate_cost_usd, summarize_trace, trace_citation_lineage
from agent.uc01 import run_uc01
from agent.uc02 import run_uc02
from agent.uc03 import run_uc03
from agent.uc04 import run_uc04
from agent.uc09 import (
    ApprovalBlockedError,
    ApprovalConflictError,
    ApprovalDecision,
)

MAX_BRIEF_CHARS = 20_000
POLL_S = 0.2
SSE_STALL_WARN_S = float(os.getenv("SSE_STALL_WARN_S", "45"))
SSE_STALL_REPEAT_S = float(os.getenv("SSE_STALL_REPEAT_S", "30"))
TERMINAL = {"output", "error"}
# run_id là uuid4().hex. Chặn mọi dạng khác vì run_id được ghép vào đường dẫn file trace.
RUN_ID_PATTERN = r"^[0-9a-f]{32}$"
_RUN_ID_RE = re.compile(RUN_ID_PATTERN)

# Cho phép test monkeypatch `main.TRACES_DIR`; mặc định theo `agent.trace.TRACES_DIR`.
TRACES_DIR: Path = _DEFAULT_TRACES_DIR
_REPO_ROOT: Path = Path(__file__).resolve().parents[2]
EVALS_RESULTS_DIR: Path = _REPO_ROOT / "evals" / "results"
BRAND_KIT_PATH: Path = _REPO_ROOT / "data" / "brand" / "brand_kit.yaml"
ALLOWLIST_PATH: Path = _REPO_ROOT / "data" / "allowlist.yaml"
PHASE2_BASELINE_FILE = "20261109T174218590862Z.json"

# Run đang chạy giữ trong RAM để stream trực tiếp qua tracer.events; lịch sử nằm ở bảng runs.
RUNS: dict[str, Tracer] = {}
ACTIVE_TASKS: set[str] = set()
_UNREACHABLE_DB_URLS: set[str] = set()

log = logging.getLogger(__name__)
app = FastAPI(title="GEO Content Writer Agent")


def _active_db_url() -> str:
    db_url = os.getenv("DATABASE_URL", "").strip()
    if not db_url or db_url in _UNREACHABLE_DB_URLS:
        return ""
    return db_url


def _traces_dir() -> Path:
    if TRACES_DIR != _DEFAULT_TRACES_DIR:
        return TRACES_DIR
    return trace_mod.TRACES_DIR


def _read_trace_file(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    events: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:  # dòng trống, hoặc dòng ghi dở khi server tắt
            continue
    return events


def _infer_status_from_events(events: list[dict[str, Any]], *, is_active: bool = False) -> str:
    if not events:
        return "running"
    last = events[-1]
    if last.get("event") == "output":
        return "done"
    if last.get("event") == "error":
        return "failed"
    # Kiểm tra xem có đang dừng ở await_approval chưa được trả lời không
    await_count = sum(
        1 for e in events if e.get("event") == "decision" and e.get("action") == "await_approval"
    )
    approval_count = sum(
        1 for e in events if e.get("event") == "decision" and e.get("action") == "approval"
    )
    if await_count > approval_count and not is_active:
        return "awaiting_approval"
    return "running"


def _infer_uc_from_events(events: list[dict[str, Any]]) -> str:
    for e in events:
        if e.get("uc") in {"uc01", "uc02", "uc03", "uc04", "uc09"}:
            return str(e["uc"])
        if e.get("event") == "node":
            return "uc09"
        if e.get("event") == "input":
            if "questions" in e:
                return "uc02"
            if "prompts" in e or "revise" in e:
                return "uc03"
            if "article_title" in e:
                return "uc04"
            if "brief" in e:
                return "uc01"
        if e.get("event") == "output":
            if "calendar" in e:
                return "uc09"
            if "article" in e:
                return "uc03"
            if "report" in e and isinstance(e["report"], dict):
                return "uc04" if "claims" in e["report"] else "uc02"
            if "prompt_set" in e:
                return "uc01"
    return "uc01"


# ---------------------------------------------------------------------------
# Lưu trữ lịch sử run: bảng `runs` trong Postgres + index local trong _traces_dir()
# ---------------------------------------------------------------------------


def _runs_index_path() -> Path:
    return _traces_dir() / "runs_index.jsonl"


def _record_run(
    run_id: str, uc: str, status: str, input_data: dict[str, Any] | None = None
) -> None:
    now_iso = datetime.now(UTC).isoformat()
    # 1. Ghi index local để test offline không có Postgres vẫn đọc được sau khi xoá RUNS
    try:
        idx_path = _runs_index_path()
        idx_path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "run_id": run_id,
            "uc": uc,
            "status": status,
            "created_at": now_iso,
        }
        with idx_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass

    # 2. Ghi vào bảng `runs` trên Postgres khi có DATABASE_URL
    db_url = _active_db_url()
    if not db_url:
        return
    try:
        from agent.db import connect, migrate

        with connect({"DATABASE_URL": db_url}) as conn:
            migrate(conn)
            if input_data is not None:
                conn.execute(
                    """
                    INSERT INTO runs (run_id, uc, status, input, created_at)
                    VALUES (%s, %s, %s, %s::jsonb, %s)
                    ON CONFLICT (run_id) DO UPDATE
                    SET status = EXCLUDED.status,
                        input = COALESCE(EXCLUDED.input, runs.input)
                    """,
                    (run_id, uc, status, json.dumps(input_data, ensure_ascii=False), now_iso),
                )
            else:
                conn.execute(
                    "UPDATE runs SET status = %s WHERE run_id = %s",
                    (status, run_id),
                )
    except Exception:
        _UNREACHABLE_DB_URLS.add(db_url)
        log.debug("Không ghi được bảng runs Postgres, dùng fallback file trace", exc_info=True)


def run_output(run_id: str) -> dict[str, Any] | None:
    """Lấy event `output` của một run (từ RAM hoặc file trace), để UC sau lấy kết quả UC trước."""
    events: list[dict[str, Any]]
    if tracer := RUNS.get(run_id):
        events = list(tracer.events)
    else:
        events = _read_trace_file(_traces_dir() / f"{run_id}.jsonl")
    for event in reversed(events):
        if event.get("event") == "output":
            return event
    return None


@app.get("/runs")
def list_runs() -> list[dict[str, Any]]:
    """Trả danh sách lịch sử các run `[{run_id, uc, status, created_at}]`, mới nhất trước."""
    by_id: dict[str, dict[str, Any]] = {}

    # 1. Đọc từ bảng `runs` trong Postgres nếu có kết nối
    db_url = _active_db_url()
    if db_url:
        try:
            from agent.db import connect, migrate

            with connect({"DATABASE_URL": db_url}) as conn:
                migrate(conn)
                rows = conn.execute(
                    "SELECT run_id, uc, status, created_at FROM runs ORDER BY created_at DESC"
                ).fetchall()
                for rid, uc, status, created_at in rows:
                    ts = (
                        created_at.isoformat()
                        if hasattr(created_at, "isoformat")
                        else str(created_at or "")
                    )
                    by_id[str(rid)] = {
                        "run_id": str(rid),
                        "uc": str(uc or "uc01"),
                        "status": str(status or "running"),
                        "created_at": ts,
                    }
        except Exception:
            _UNREACHABLE_DB_URLS.add(db_url)
            log.debug("Không đọc được bảng runs Postgres, dùng fallback file trace", exc_info=True)

    # 2. Đọc từ runs_index.jsonl trong _traces_dir()
    idx_path = _runs_index_path()
    if idx_path.is_file():
        for line in idx_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            rid = rec.get("run_id")
            if not rid:
                continue
            if rid not in by_id:
                by_id[rid] = {
                    "run_id": rid,
                    "uc": rec.get("uc", "uc01"),
                    "status": rec.get("status", "running"),
                    "created_at": rec.get("created_at", ""),
                }
            else:
                by_id[rid]["status"] = rec.get("status", by_id[rid]["status"])

    # 3. Quét thêm các file trace <run_id>.jsonl trong _traces_dir() và đồng bộ trạng thái thực tế
    tdir = _traces_dir()
    if tdir.is_dir():
        for path in tdir.glob("*.jsonl"):
            rid = path.stem
            if not _RUN_ID_RE.fullmatch(rid):
                continue
            evs = _read_trace_file(path)
            if not evs:
                continue
            inferred_status = _infer_status_from_events(evs, is_active=(rid in ACTIVE_TASKS))
            if rid not in by_id:
                by_id[rid] = {
                    "run_id": rid,
                    "uc": _infer_uc_from_events(evs),
                    "status": inferred_status,
                    "created_at": str(evs[0].get("ts", "")),
                }
            else:
                by_id[rid]["status"] = inferred_status

    # 4. Cập nhật từ các run đang nằm trong RAM (RUNS)
    for rid, tracer in list(RUNS.items()):
        if not _RUN_ID_RE.fullmatch(rid):
            continue
        evs = list(tracer.events)
        if not evs:
            continue
        inferred_status = _infer_status_from_events(evs, is_active=(rid in ACTIVE_TASKS))
        if rid not in by_id:
            by_id[rid] = {
                "run_id": rid,
                "uc": _infer_uc_from_events(evs),
                "status": inferred_status,
                "created_at": str(evs[0].get("ts", "")),
            }
        else:
            by_id[rid]["status"] = inferred_status

    # Chỉ trả các run hợp lệ còn dữ liệu trace (RAM hoặc đĩa) để mở lại không bị 404/422.
    items = [
        rec
        for rid, rec in by_id.items()
        if _RUN_ID_RE.fullmatch(rid) and (rid in RUNS or (tdir / f"{rid}.jsonl").is_file())
    ]
    items.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    return items


# ---------------------------------------------------------------------------
# Dependencies & Khung đăng ký chạy tác vụ nền cho các UC
# ---------------------------------------------------------------------------


def get_llm() -> LLM | None:
    """None: mỗi UC tự tạo GeminiLLM từ .env. Test thay bằng FakeLLM qua dependency_overrides."""
    load_dotenv(override=True)
    return None


def get_uc03_kb() -> KB | None:
    """Kho cho UC-03/04/09: Postgres nếu có DATABASE_URL, không thì None để dùng kho offline.
    Test thay qua dependency_overrides."""
    db_url = _active_db_url()
    if not db_url:
        return None
    try:
        from agent.db import connect, migrate
        from agent.kb import PgKB

        conn = connect({"DATABASE_URL": db_url})
        migrate(conn)
        return PgKB(conn)
    except Exception:
        _UNREACHABLE_DB_URLS.add(db_url)
        log.warning("không kết nối được Postgres, dùng kho offline", exc_info=True)
        return None


def _run_background_uc(
    uc: str,
    tracer: Tracer,
    fn: Callable[[Tracer], None],
) -> None:
    """Thực thi hàm của UC trong tác vụ nền, đảm bảo ghi event `error` nếu gặp lỗi bất ngờ
    và cập nhật trạng thái vào bảng `runs`."""
    try:
        fn(tracer)
    except Exception as e:
        if not tracer.events or tracer.events[-1]["event"] != "error":
            tracer.log("error", reason="internal_error", message=f"{type(e).__name__}: {e}")
            log.exception("run %s (%s) lỗi", tracer.run_id, uc)
    finally:
        ACTIVE_TASKS.discard(tracer.run_id)
        final_status = _infer_status_from_events(list(tracer.events), is_active=False)
        _record_run(tracer.run_id, uc, final_status)


def _start_uc_run(
    uc: str,
    input_data: dict[str, Any],
    background: BackgroundTasks,
    fn: Callable[[Tracer], None],
) -> dict[str, str]:
    tracer = Tracer(uuid4().hex, traces_dir=_traces_dir())
    RUNS[tracer.run_id] = tracer  # cất trước khi trả về: client mở /events ngay sau đó
    ACTIVE_TASKS.add(tracer.run_id)
    _record_run(tracer.run_id, uc, "running", input_data)
    background.add_task(_run_background_uc, uc, tracer, fn)
    return {"run_id": tracer.run_id}


# ---------------------------------------------------------------------------
# Routes: POST /runs/{uc} (uc01, uc02, uc03, uc04, uc09)
# ---------------------------------------------------------------------------


class RunRequest(BaseModel):
    # Brief rỗng, số chủ đề sai do run_uc01 kiểm, để run bị từ chối vẫn có trace (HR-05).
    brief: str = Field(max_length=MAX_BRIEF_CHARS)
    topics: list[str]


@app.post("/runs/uc01")
def create_run_uc01(
    req: RunRequest,
    background: BackgroundTasks,
    llm: Annotated[LLM | None, Depends(get_llm)],
) -> dict[str, str]:
    return _start_uc_run(
        "uc01",
        req.model_dump(mode="json"),
        background,
        lambda tracer: execute_run(req, llm, tracer),
    )


def execute_run(req: RunRequest, llm: LLM | None, tracer: Tracer) -> None:
    """Chạy UC-01; lỗi nào cũng phải kết thúc trace bằng event `error`, nếu không stream chờ mãi."""
    try:
        run_uc01(req.brief, req.topics, llm=llm, tracer=tracer)
    except Exception as e:
        if not tracer.events or tracer.events[-1]["event"] != "error":
            tracer.log("error", reason="internal_error", message=f"{type(e).__name__}: {e}")
            log.exception("run %s lỗi", tracer.run_id)


class UC02RunRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=1000)
    questions: list[str] = Field(min_length=1, max_length=20)


@app.post("/runs/uc02")
def create_run_uc02(
    req: UC02RunRequest,
    background: BackgroundTasks,
    llm: Annotated[LLM | None, Depends(get_llm)],
) -> dict[str, str]:
    return _start_uc_run(
        "uc02",
        req.model_dump(mode="json"),
        background,
        lambda tracer: execute_run_uc02(req, llm, tracer),
    )


def execute_run_uc02(req: UC02RunRequest, llm: LLM | None, tracer: Tracer) -> None:
    """Chạy UC-02 trong tác vụ nền."""
    try:
        db_url = os.getenv("DATABASE_URL")
        kb: KB
        if db_url:
            try:
                from agent.db import connect, migrate
                from agent.kb import PgKB

                conn = connect({"DATABASE_URL": db_url})
                migrate(conn)
                kb = PgKB(conn)
            except Exception:
                kb = MemoryKB()
        else:
            kb = MemoryKB()
        run_uc02(req.topic, req.questions, kb=kb, llm=llm, tracer=tracer)
    except Exception as e:
        if not tracer.events or tracer.events[-1]["event"] != "error":
            tracer.log("error", reason="internal_error", message=f"{type(e).__name__}: {e}")
            log.exception("run uc02 %s lỗi", tracer.run_id)


class UC03RunRequest(BaseModel):
    # Kiểm sâu (prompt trùng id, quá nhiều prompt) do run_uc03 làm, để run bị từ chối có trace.
    topic: str = Field(min_length=1, max_length=1000)
    prompts: list[Prompt] = Field(min_length=1, max_length=50)


@app.post("/runs/uc03")
def create_run_uc03(
    req: UC03RunRequest,
    background: BackgroundTasks,
    llm: Annotated[LLM | None, Depends(get_llm)],
    kb: Annotated[KB | None, Depends(get_uc03_kb)],
) -> dict[str, str]:
    return _start_uc_run(
        "uc03",
        req.model_dump(mode="json"),
        background,
        lambda tracer: execute_run_uc03(req, llm, kb, tracer),
    )


def execute_run_uc03(req: UC03RunRequest, llm: LLM | None, kb: KB | None, tracer: Tracer) -> None:
    """Chạy UC-03 trong tác vụ nền; lỗi nào cũng kết thúc trace bằng event `error`."""
    try:
        run_uc03(req.topic, req.prompts, kb=kb, llm=llm, tracer=tracer)
    except Exception as e:
        if not tracer.events or tracer.events[-1]["event"] != "error":
            tracer.log("error", reason="internal_error", message=f"{type(e).__name__}: {e}")
            log.exception("run uc03 %s lỗi", tracer.run_id)


class UC04RunRequest(BaseModel):
    article: Article


@app.post("/runs/uc04")
def create_run_uc04(
    req: UC04RunRequest,
    background: BackgroundTasks,
    llm: Annotated[LLM | None, Depends(get_llm)],
    kb: Annotated[KB | None, Depends(get_uc03_kb)],
) -> dict[str, str]:
    return _start_uc_run(
        "uc04",
        req.model_dump(mode="json"),
        background,
        lambda tracer: execute_run_uc04(req, llm, kb, tracer),
    )


def execute_run_uc04(req: UC04RunRequest, llm: LLM | None, kb: KB | None, tracer: Tracer) -> None:
    """Chạy UC-04 trong tác vụ nền; lỗi nào cũng kết thúc trace bằng event `error`."""
    try:
        run_uc04(req.article, kb=kb, llm=llm, tracer=tracer)
    except Exception as e:
        if not tracer.events or tracer.events[-1]["event"] != "error":
            tracer.log("error", reason="internal_error", message=f"{type(e).__name__}: {e}")
            log.exception("run uc04 %s lỗi", tracer.run_id)


class UC09RunRequest(BaseModel):
    brief: str = Field(max_length=MAX_BRIEF_CHARS)
    topics: list[str]
    auto_approve: bool = False


@app.post("/runs/uc09")
def create_run_uc09(
    req: UC09RunRequest,
    background: BackgroundTasks,
    llm: Annotated[LLM | None, Depends(get_llm)],
    kb: Annotated[KB | None, Depends(get_uc03_kb)],
) -> dict[str, str]:
    return _start_uc_run(
        "uc09",
        req.model_dump(mode="json"),
        background,
        lambda tracer: execute_run_uc09(req, llm, kb, tracer),
    )


def _open_brand_memory_store() -> tuple[BrandMemoryStore, Any | None]:
    """Mở PgBrandMemoryStore khi Postgres sẵn sàng; ngược lại dùng file JSON theo _traces_dir."""
    db_url = _active_db_url()
    if db_url:
        try:
            from agent.db import connect, migrate

            conn = connect({"DATABASE_URL": db_url})
            try:
                migrate(conn)
            except Exception:
                conn.close()
                raise
            return PgBrandMemoryStore(conn), conn
        except Exception:
            _UNREACHABLE_DB_URLS.add(db_url)
            log.warning(
                "không kết nối được Postgres cho brand_memory, dùng file JSON",
                exc_info=True,
            )
    return InMemoryBrandMemoryStore(_traces_dir() / "brand_memory.json"), None


def get_brand_memory_store() -> Iterator[BrandMemoryStore]:
    """Dependency cung cấp BrandMemoryStore và đóng kết nối Postgres sau request."""
    store, conn = _open_brand_memory_store()
    try:
        yield store
    finally:
        if conn is not None:
            conn.close()


def execute_run_uc09(req: UC09RunRequest, llm: LLM | None, kb: KB | None, tracer: Tracer) -> None:
    """Chạy workflow LangGraph của UC-09 trong tác vụ nền."""
    mem_store, mem_conn = _open_brand_memory_store()
    try:
        saver = make_checkpointer(run_id=tracer.run_id, traces_dir=_traces_dir())
        graph = build_graph(saver, tracer=tracer, llm=llm, kb=kb, memory_store=mem_store)
        start_graph(
            graph,
            tracer.run_id,
            brief=req.brief,
            topics=req.topics,
            auto_approve=req.auto_approve,
        )
    except Exception as e:
        if not tracer.events or tracer.events[-1]["event"] != "error":
            tracer.log("error", reason="internal_error", message=f"{type(e).__name__}: {e}")
            log.exception("run uc09 %s lỗi", tracer.run_id)
    finally:
        if mem_conn is not None:
            mem_conn.close()


@app.post("/runs/{run_id}/approval", status_code=202)
def approve_run(
    run_id: Annotated[str, UrlPath(pattern=RUN_ID_PATTERN)],
    decision: ApprovalDecision,
    background: BackgroundTasks,
    llm: Annotated[LLM | None, Depends(get_llm)],
    kb: Annotated[KB | None, Depends(get_uc03_kb)],
    memory_store: Annotated[BrandMemoryStore, Depends(get_brand_memory_store)],
) -> JSONResponse:
    """Gửi quyết định duyệt (approve / reject) cho bài đang dừng chờ duyệt của UC-09.

    - Run không chờ duyệt -> 409.
    - approve khi blocking_claims khác rỗng -> 409 kèm danh sách claim chặn.
    """
    if run_id in ACTIVE_TASKS:
        raise HTTPException(409, f"Run {run_id} đang thực thi, chưa ở trạng thái chờ duyệt")

    tracer = RUNS.get(run_id)
    if tracer is None:
        tracer = Tracer(run_id, traces_dir=_traces_dir())
    saver = make_checkpointer(run_id=run_id, traces_dir=_traces_dir())
    graph = build_graph(saver, tracer=tracer, llm=llm, kb=kb, memory_store=memory_store)

    try:
        validate_approval_state(graph, run_id, decision)
    except ApprovalBlockedError as e:
        raise HTTPException(
            409,
            detail={
                "message": str(e),
                "blocking_claims": e.blocking,
                "claims": e.blocking,
            },
        ) from e
    except ApprovalConflictError as e:
        raise HTTPException(409, detail=str(e)) from e

    RUNS[run_id] = tracer
    ACTIVE_TASKS.add(run_id)
    _record_run(run_id, "uc09", "running")
    background.add_task(
        _run_background_uc,
        "uc09",
        tracer,
        lambda t: execute_approve_uc09(run_id, decision, llm, kb, t),
    )
    return JSONResponse({"run_id": run_id, "status": "accepted"}, status_code=202)


def execute_approve_uc09(
    run_id: str,
    decision: ApprovalDecision,
    llm: LLM | None,
    kb: KB | None,
    tracer: Tracer,
) -> None:
    mem_store, mem_conn = _open_brand_memory_store()
    try:
        saver = make_checkpointer(run_id=run_id, traces_dir=_traces_dir())
        graph = build_graph(saver, tracer=tracer, llm=llm, kb=kb, memory_store=mem_store)
        approve_graph(graph, run_id, decision)
    except Exception as e:
        if not tracer.events or tracer.events[-1]["event"] != "error":
            tracer.log("error", reason="internal_error", message=f"{type(e).__name__}: {e}")
            log.exception("approve uc09 %s lỗi", run_id)
    finally:
        if mem_conn is not None:
            mem_conn.close()


@app.post("/runs/{run_id}/resume", status_code=202)
def resume_run(
    run_id: Annotated[str, UrlPath(pattern=RUN_ID_PATTERN)],
    background: BackgroundTasks,
    llm: Annotated[LLM | None, Depends(get_llm)],
    kb: Annotated[KB | None, Depends(get_uc03_kb)],
    memory_store: Annotated[BrandMemoryStore, Depends(get_brand_memory_store)],
) -> JSONResponse:
    """Chạy tiếp một run UC-09 đang dở từ checkpoint."""
    if run_id in ACTIVE_TASKS:
        raise HTTPException(409, f"Run {run_id} đang chạy")

    tracer = RUNS.get(run_id)
    if tracer is None:
        tracer = Tracer(run_id, traces_dir=_traces_dir())
    saver = make_checkpointer(run_id=run_id, traces_dir=_traces_dir())
    graph = build_graph(saver, tracer=tracer, llm=llm, kb=kb, memory_store=memory_store)
    snap = graph.get_state(graph_config(run_id))
    if not snap or not snap.values:
        raise HTTPException(404, f"Không tìm thấy checkpoint cho run {run_id}")

    RUNS[run_id] = tracer
    ACTIVE_TASKS.add(run_id)
    _record_run(run_id, "uc09", "running")
    background.add_task(
        _run_background_uc,
        "uc09",
        tracer,
        lambda t: execute_resume_uc09(run_id, llm, kb, t),
    )
    return JSONResponse({"run_id": run_id, "status": "accepted"}, status_code=202)


def execute_resume_uc09(
    run_id: str,
    llm: LLM | None,
    kb: KB | None,
    tracer: Tracer,
) -> None:
    mem_store, mem_conn = _open_brand_memory_store()
    try:
        saver = make_checkpointer(run_id=run_id, traces_dir=_traces_dir())
        graph = build_graph(saver, tracer=tracer, llm=llm, kb=kb, memory_store=mem_store)
        resume_graph(graph, run_id)
    except Exception as e:
        if not tracer.events or tracer.events[-1]["event"] != "error":
            tracer.log("error", reason="internal_error", message=f"{type(e).__name__}: {e}")
            log.exception("resume uc09 %s lỗi", run_id)
    finally:
        if mem_conn is not None:
            mem_conn.close()


# ---------------------------------------------------------------------------
# Stream SSE: GET /runs/{run_id}/events
# ---------------------------------------------------------------------------


def _is_terminal(event: dict[str, Any], events: list[dict[str, Any]]) -> bool:
    kind = event.get("event")
    if kind == "error":
        return True
    if kind == "output":
        is_uc09 = any(e.get("event") == "node" or e.get("uc") == "uc09" for e in events)
        if is_uc09:
            return event.get("uc") == "uc09" or "calendar" in event
        return True
    return False


async def follow(
    events: list[dict],
    live: bool | Callable[[], bool] = True,
    *,
    stall_warn_s: float = SSE_STALL_WARN_S,
    stall_repeat_s: float = SSE_STALL_REPEAT_S,
) -> AsyncIterator[dict]:
    """Phát lần lượt các event; dừng sau `output`/`error` cuối của run. `live`: chờ event mới.

    Khi `live` đang chạy mà không có event mới quá `stall_warn_s` giây, phát sự kiện tổng hợp
    `decision` (`action="stall_warning"`) để UI báo cho người dùng (không ghi vào file trace).
    """
    sent = 0
    last_activity = time.monotonic()
    next_warn_at = stall_warn_s
    sleep_s = min(POLL_S, max(0.01, stall_warn_s / 2)) if 0 < stall_warn_s < POLL_S else POLL_S
    while True:
        progressed = False
        while sent < len(events):
            event = events[sent]
            sent += 1
            progressed = True
            yield event
            if _is_terminal(event, events):
                return
        if progressed:
            last_activity = time.monotonic()
            next_warn_at = stall_warn_s
        still_live = live() if callable(live) else live
        if not still_live and sent >= len(events):
            return
        if still_live and stall_warn_s > 0:
            idle_s = time.monotonic() - last_activity
            if idle_s >= next_warn_at:
                run_id = str(events[0].get("run_id", "")) if events else ""
                idle_int = int(idle_s)
                yield {
                    "ts": datetime.now(UTC).isoformat(),
                    "run_id": run_id,
                    "event": "decision",
                    "action": "stall_warning",
                    "idle_seconds": idle_int,
                    "message": (
                        f"Phiên chạy chưa có phản hồi mới sau {idle_int} giây "
                        "(có thể đang chờ API hoặc giới hạn tốc độ)."
                    ),
                }
                next_warn_at = idle_s + max(stall_repeat_s, sleep_s)
        await asyncio.sleep(sleep_s)


def find_events(
    run_id: Annotated[str, UrlPath(pattern=RUN_ID_PATTERN)],
) -> tuple[list[dict], bool | Callable[[], bool]]:
    """Dependency: tìm run trước khi stream bắt đầu, để còn trả được 404.

    Run đang có trong RAM thì theo dõi tiếp khi tác vụ nền đang chạy; không có thì phát lại file
    trace một lần.
    """
    if tracer := RUNS.get(run_id):
        return tracer.events, (lambda: run_id in ACTIVE_TASKS)
    path = _traces_dir() / f"{run_id}.jsonl"
    if not path.exists():
        raise HTTPException(404, "Không tìm thấy run")
    return _read_trace_file(path), False


@app.get("/runs/{run_id}/events", response_class=EventSourceResponse)
async def run_events(
    source: Annotated[tuple[list[dict], bool | Callable[[], bool]], Depends(find_events)],
) -> AsyncIterable[dict]:
    async for event in follow(*source):
        yield event


# ---------------------------------------------------------------------------
# Phase 3 Task 6: Trace Inspector, Brand Memory CRUD & Eval Dashboard API
# ---------------------------------------------------------------------------


@app.get("/runs/{run_id}/trace")
def get_run_trace(
    run_id: Annotated[str, UrlPath(pattern=RUN_ID_PATTERN)],
) -> dict[str, Any]:
    """Trả toàn bộ trace, thống kê vận hành (`summary`) và bảng tra ngược trích dẫn của một run."""
    if tracer := RUNS.get(run_id):
        events = list(tracer.events)
    else:
        path = _traces_dir() / f"{run_id}.jsonl"
        if not path.exists():
            raise HTTPException(404, "Không tìm thấy run")
        events = _read_trace_file(path)

    status = _infer_status_from_events(events, is_active=(run_id in ACTIVE_TASKS))
    uc = _infer_uc_from_events(events)
    summary = summarize_trace(events)
    summary["status"] = status
    lineage = trace_citation_lineage(events)

    return {
        "run_id": run_id,
        "uc": uc,
        "status": status,
        "summary": summary,
        "events": events,
        "citation_lineage": lineage,
    }


class BrandMemoryPayload(BaseModel):
    category: MemoryCategory
    key: str = Field(min_length=1, max_length=200)
    value: str = Field(min_length=1, max_length=2000)
    ttl_days: int = Field(default=DEFAULT_TTL_DAYS, ge=1, le=365)


@app.get("/brand-memory", response_model=list[BrandMemoryItem])
def list_brand_memories(
    store: Annotated[BrandMemoryStore, Depends(get_brand_memory_store)],
    category: Annotated[MemoryCategory | None, Query()] = None,
) -> list[BrandMemoryItem]:
    """Trả danh sách các mục bộ nhớ thương hiệu còn hiệu lực (chưa hết hạn TTL)."""
    return store.list_all(category=category)


@app.post("/brand-memory", response_model=BrandMemoryItem, status_code=201)
def create_brand_memory(
    payload: BrandMemoryPayload,
    store: Annotated[BrandMemoryStore, Depends(get_brand_memory_store)],
) -> BrandMemoryItem:
    """Thêm hoặc cập nhật theo (category, key) một mục bộ nhớ thương hiệu; chặn PII bằng 422."""
    try:
        return store.put(
            payload.category,
            payload.key,
            payload.value,
            ttl_days=payload.ttl_days,
        )
    except PIIError as e:
        raise HTTPException(
            422,
            detail={"message": str(e), "violations": e.reasons},
        ) from e
    except ValueError as e:
        raise HTTPException(422, detail=str(e)) from e


@app.put("/brand-memory/{item_id}", response_model=BrandMemoryItem)
def update_brand_memory(
    item_id: str,
    payload: BrandMemoryPayload,
    store: Annotated[BrandMemoryStore, Depends(get_brand_memory_store)],
) -> BrandMemoryItem:
    """Cập nhật một mục bộ nhớ thương hiệu theo `item_id`; không có -> 404, chứa PII -> 422."""
    existing = store.get(item_id)
    if existing is None:
        raise HTTPException(404, detail=f"Không tìm thấy mục bộ nhớ {item_id}")
    try:
        return store.put(
            payload.category,
            payload.key,
            payload.value,
            item_id=item_id,
            source_run_id=existing.source_run_id,
            ttl_days=payload.ttl_days,
        )
    except PIIError as e:
        raise HTTPException(
            422,
            detail={"message": str(e), "violations": e.reasons},
        ) from e
    except ValueError as e:
        raise HTTPException(422, detail=str(e)) from e


@app.delete("/brand-memory/{item_id}")
def delete_brand_memory(
    item_id: str,
    store: Annotated[BrandMemoryStore, Depends(get_brand_memory_store)],
) -> dict[str, str]:
    """Xoá một mục bộ nhớ thương hiệu; mục đã xoá không còn hiệu lực ở lần chạy tiếp theo."""
    if not store.delete(item_id):
        raise HTTPException(404, detail=f"Không tìm thấy mục bộ nhớ {item_id}")
    return {"deleted": item_id}


# ---------------------------------------------------------------------------
# Eval Dashboard & Regression API: GET /evals/latest
# ---------------------------------------------------------------------------

_REGRESSION_METRICS: tuple[str, ...] = (
    "pass_rate",
    "avg_repairs_per_case",
    "avg_tokens_per_case",
    "avg_runtime_seconds",
    "recall_at_5",
    "intent_accuracy",
    "claim_accuracy",
    "avg_cost_usd",
)


def _validate_eval_filename(name: str) -> str:
    clean = name.strip()
    if (
        not clean
        or "/" in clean
        or "\\" in clean
        or ".." in clean
        or Path(clean).name != clean
        or not clean.endswith(".json")
    ):
        raise HTTPException(400, detail="Tên file report eval không hợp lệ")
    return clean


def _enrich_eval_costs(report: dict[str, Any]) -> dict[str, Any]:
    """Bổ sung avg_cost_usd / total_cost_usd cho các report Phase 2 chưa ghi sẵn trường chi phí."""
    model = str(report.get("model") or "")

    def enrich_summary(s: dict[str, Any]) -> dict[str, Any]:
        out = dict(s)
        tok = out.get("avg_tokens_per_case")
        if out.get("avg_cost_usd") is None and isinstance(tok, dict):
            in_t = tok.get("input")
            out_t = tok.get("output")
            if isinstance(in_t, (int, float)) and isinstance(out_t, (int, float)):
                out["avg_cost_usd"] = estimate_cost_usd(round(in_t), round(out_t), model)
        total_cases = out.get("total_cases")
        if (
            out.get("total_cost_usd") is None
            and isinstance(out.get("avg_cost_usd"), (int, float))
            and isinstance(total_cases, int)
        ):
            out["total_cost_usd"] = round(out["avg_cost_usd"] * total_cases, 6)
        return out

    enriched = dict(report)
    if isinstance(enriched.get("summary"), dict):
        enriched["summary"] = enrich_summary(enriched["summary"])
    if isinstance(enriched.get("by_uc"), dict):
        new_by_uc: dict[str, Any] = {}
        for uc_name, uc_data in enriched["by_uc"].items():
            if isinstance(uc_data, dict):
                copy_uc = dict(uc_data)
                if isinstance(copy_uc.get("summary"), dict):
                    copy_uc["summary"] = enrich_summary(copy_uc["summary"])
                new_by_uc[uc_name] = copy_uc
            else:
                new_by_uc[uc_name] = uc_data
        enriched["by_uc"] = new_by_uc
    return enriched


def _metric_value(summary: dict[str, Any] | None, metric: str) -> float | None:
    if not isinstance(summary, dict):
        return None
    val = summary.get(metric)
    if metric == "avg_tokens_per_case" and isinstance(val, dict):
        val = val.get("total")
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    return None


def _diff_summary_metrics(
    base_summary: dict[str, Any] | None,
    curr_summary: dict[str, Any] | None,
) -> dict[str, dict[str, float | None]]:
    deltas: dict[str, dict[str, float | None]] = {}
    for metric in _REGRESSION_METRICS:
        b_val = _metric_value(base_summary, metric)
        c_val = _metric_value(curr_summary, metric)
        if b_val is None and c_val is None:
            continue
        delta = round(c_val - b_val, 6) if (b_val is not None and c_val is not None) else None
        deltas[metric] = {"baseline": b_val, "current": c_val, "delta": delta}
    return deltas


def _compare_eval_reports(baseline: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    """Tính chênh lệch regression giữa 2 report; ưu tiên dùng `evals.run.compare_reports` nếu có."""
    try:
        import evals.run as evals_run

        compare_fn = getattr(evals_run, "compare_reports", None)
        if callable(compare_fn):
            raw = compare_fn(baseline, current)
            if (
                isinstance(raw, dict)
                and isinstance(raw.get("overall"), dict)
                and isinstance(raw.get("by_uc"), dict)
                and all(
                    isinstance(v, dict) and "delta" in v for v in raw["overall"].values()
                )
            ):
                return raw
    except Exception:
        log.debug("Fallback sang hàm so sánh regression nội bộ", exc_info=True)

    base_ucs = baseline.get("by_uc") if isinstance(baseline.get("by_uc"), dict) else {}
    curr_ucs = current.get("by_uc") if isinstance(current.get("by_uc"), dict) else {}
    all_ucs = sorted(set(base_ucs) | set(curr_ucs))

    by_uc_diff: dict[str, Any] = {}
    for uc_name in all_ucs:
        base_entry = base_ucs.get(uc_name)
        curr_entry = curr_ucs.get(uc_name)
        b_sum = base_entry.get("summary") if isinstance(base_entry, dict) else None
        c_sum = curr_entry.get("summary") if isinstance(curr_entry, dict) else None
        by_uc_diff[uc_name] = _diff_summary_metrics(b_sum, c_sum)

    return {
        "baseline_timestamp": baseline.get("timestamp"),
        "current_timestamp": current.get("timestamp"),
        "baseline_mode": baseline.get("mode"),
        "current_mode": current.get("mode"),
        "baseline_model": baseline.get("model"),
        "current_model": current.get("model"),
        "overall": _diff_summary_metrics(baseline.get("summary"), current.get("summary")),
        "by_uc": by_uc_diff,
    }


def _load_eval_reports() -> list[tuple[str, dict[str, Any]]]:
    """Đọc mọi report tổng hợp (có `summary` và `by_uc`) trong EVALS_RESULTS_DIR, cũ -> mới."""
    results_dir = EVALS_RESULTS_DIR
    if not results_dir.is_dir():
        return []
    loaded: list[tuple[str, dict[str, Any]]] = []
    for path in results_dir.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if (
            isinstance(data, dict)
            and isinstance(data.get("summary"), dict)
            and isinstance(data.get("by_uc"), dict)
        ):
            loaded.append((path.name, _enrich_eval_costs(data)))

    loaded.sort(key=lambda pair: (str(pair[1].get("timestamp") or ""), pair[0]))
    return loaded


@app.get("/evals/latest")
def get_evals_latest(
    file: Annotated[str | None, Query()] = None,
    baseline: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    """Trả report eval mới nhất (hoặc `?file=`) kèm bảng so sánh regression từ `evals/results/`."""
    if file is not None:
        file = _validate_eval_filename(file)
    if baseline is not None:
        baseline = _validate_eval_filename(baseline)

    reports = _load_eval_reports()
    by_name = dict(reports)

    if not reports:
        if file is not None or baseline is not None:
            raise HTTPException(404, detail="Không tìm thấy file report eval")
        return {
            "available": False,
            "filename": None,
            "report": None,
            "baseline_filename": None,
            "baseline": None,
            "regression": None,
            "available_reports": [],
        }

    if file is not None:
        if file not in by_name:
            raise HTTPException(404, detail=f"Không tìm thấy report eval {file}")
        curr_name, curr_report = file, by_name[file]
    else:
        curr_name, curr_report = reports[-1]

    base_name: str | None = None
    base_report: dict[str, Any] | None = None
    if baseline is not None:
        if baseline not in by_name:
            raise HTTPException(404, detail=f"Không tìm thấy report baseline {baseline}")
        base_name, base_report = baseline, by_name[baseline]
    elif len(reports) >= 2:
        curr_mode = curr_report.get("mode")
        others = [(n, r) for n, r in reports if n != curr_name]
        same_mode = [(n, r) for n, r in others if r.get("mode") == curr_mode]
        if any(n == PHASE2_BASELINE_FILE for n, _ in same_mode):
            base_name = PHASE2_BASELINE_FILE
            base_report = by_name[PHASE2_BASELINE_FILE]
        elif same_mode:
            base_name, base_report = same_mode[-1]
        elif any(n == PHASE2_BASELINE_FILE for n, _ in others):
            base_name = PHASE2_BASELINE_FILE
            base_report = by_name[PHASE2_BASELINE_FILE]
        else:
            base_name, base_report = others[-1]

    regression = (
        _compare_eval_reports(base_report, curr_report)
        if base_report is not None
        else None
    )

    available_meta = [
        {
            "filename": name,
            "timestamp": rep.get("timestamp"),
            "mode": rep.get("mode"),
            "model": rep.get("model"),
            "total_cases": rep["summary"].get("total_cases", 0),
            "passed": rep["summary"].get("passed", 0),
            "pass_rate": rep["summary"].get("pass_rate", 0.0),
            "ucs": sorted(rep["by_uc"].keys()),
        }
        for name, rep in reversed(reports)
    ]

    return {
        "available": True,
        "filename": curr_name,
        "report": curr_report,
        "baseline_filename": base_name,
        "baseline": base_report,
        "regression": regression,
        "available_reports": available_meta,
    }


# ---------------------------------------------------------------------------
# Workspace Config API (read-only): GET /workspace/config
# ---------------------------------------------------------------------------

_FALLBACK_DEFAULT_BRIEF = (
    "Skyveil là thương hiệu sơn và vật liệu chống nóng mái nhà tại TP.HCM, Đồng Nai, Tây Ninh. "
    "Dòng sản phẩm chính: Skyveil R200, D500, P100."
)


def _load_yaml_dict(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        log.warning("Không đọc được file cấu hình YAML %s", path, exc_info=True)
        return None
    return data if isinstance(data, dict) else None


def _build_default_brief(brand_kit: dict[str, Any] | None) -> str:
    if not brand_kit:
        return _FALLBACK_DEFAULT_BRIEF
    parts: list[str] = []
    if about := str(brand_kit.get("about") or "").strip():
        parts.append(about)
    if mission := str(brand_kit.get("mission") or "").strip():
        parts.append(f"Sứ mệnh: {mission}")
    service_area = brand_kit.get("service_area")
    if isinstance(service_area, dict):
        construction = service_area.get("construction")
        if isinstance(construction, list) and construction:
            parts.append(f"Khu vực thi công: {', '.join(str(x) for x in construction)}.")
    products = brand_kit.get("products")
    if isinstance(products, list) and products:
        names = [
            str(p.get("name", "")).strip()
            for p in products
            if isinstance(p, dict) and p.get("name")
        ]
        if names:
            parts.append(f"Sản phẩm và dịch vụ chính: {'; '.join(names)}.")
    voice = brand_kit.get("brand_voice")
    if isinstance(voice, dict) and voice.get("tone"):
        parts.append(f"Giọng văn: {str(voice['tone']).strip()}")
    return "\n".join(parts) if parts else _FALLBACK_DEFAULT_BRIEF


def _group_allowlist(raw: dict[str, Any] | None) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {"A": [], "B": [], "C": []}
    domains = raw.get("domains") if isinstance(raw, dict) else None
    if isinstance(domains, dict):
        for domain, tier in domains.items():
            tier_key = str(tier).strip().upper()
            if tier_key in grouped:
                grouped[tier_key].append(str(domain).strip())
    for key in grouped:
        grouped[key].sort()
    return grouped


@app.get("/workspace/config")
def get_workspace_config() -> dict[str, Any]:
    """Trả cấu hình chỉ đọc cho ứng dụng doanh nghiệp: Brand Kit, Allowlist và Governance."""
    brand_kit = _load_yaml_dict(BRAND_KIT_PATH)
    allowlist_raw = _load_yaml_dict(ALLOWLIST_PATH)
    return {
        "brand_kit": brand_kit,
        "default_brief": _build_default_brief(brand_kit),
        "default_topics": ["sơn chống nóng mái tôn"],
        "allowlist": _group_allowlist(allowlist_raw),
        "governance": {
            "max_ngram_similarity": 0.05,
            "memory_ttl_days": DEFAULT_TTL_DAYS,
            "pii_blocked": True,
            "approval_locks_unverified_numbers": True,
            "fact_checker_tools": ["kb_search", "web_search", "fetch_url"],
        },
    }

