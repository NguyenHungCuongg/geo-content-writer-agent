"""Trace của mỗi lần chạy: input, output, tool call, skill invocation, lỗi, quyết định.

Mỗi sự kiện được giữ trong bộ nhớ (``tracer.events``, app stream qua SSE) rồi ghi ngay vào
``traces/<run_id>.jsonl`` ở gốc repo (một dòng JSON mỗi event).
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

EVENTS = frozenset(
    {"input", "llm_call", "tool_call", "skill_invocation", "error", "decision", "output", "node"}
)

# Neo theo gốc repo, không theo thư mục đang chạy: backend phát lại trace từ đây (Task 7).
TRACES_DIR = Path(__file__).resolve().parents[1] / "traces"

# Bảng giá USD / 1M token (input, output) cho Gemini Flash / Flash-Lite / Pro.
DEFAULT_PRICE_PER_1M: tuple[float, float] = (0.10, 0.40)
_MODEL_PRICES_PER_1M: tuple[tuple[str, tuple[float, float]], ...] = (
    ("flash-lite", (0.10, 0.40)),
    ("pro", (1.25, 10.00)),
    ("2.5-flash", (0.30, 2.50)),
    ("2.0-flash", (0.10, 0.40)),
)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+(?=[\"“(\[]?[A-ZÀ-Ỹ0-9])")
_INLINE_MD_RE = re.compile(r"\*\*|__|`")

log = logging.getLogger(__name__)


class Tracer:
    def __init__(self, run_id: str, *, traces_dir: Path | None = None):
        self.run_id = run_id
        self.events: list[dict] = []
        self.path = (traces_dir or TRACES_DIR) / f"{run_id}.jsonl"
        self._load_existing()

    def _load_existing(self) -> None:
        """Khi resume cùng run_id, nạp lại các dòng đã ghi để bộ nhớ giữ trọn lịch sử."""
        try:
            if not self.path.is_file():
                return
            for line in self.path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    self.events.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        except OSError:
            pass

    def log(self, event: str, **data) -> None:
        if event not in EVENTS:
            raise ValueError(f"event không hợp lệ: {event}, phải thuộc {sorted(EVENTS)}")
        record = {
            "ts": datetime.now(UTC).isoformat(),
            "run_id": self.run_id,
            "event": event,
            **data,
        }
        self.events.append(record)  # trước khi ghi file: stream của app đọc từ đây
        self._write(record)

    def _write(self, record: dict) -> None:
        """Append một dòng JSON. Ghi hỏng thì chỉ cảnh báo: trace lỗi không được làm hỏng run."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        except OSError:
            log.warning("không ghi được trace %s", self.path, exc_info=True)


def estimate_cost_usd(input_tokens: int, output_tokens: int, model: str = "") -> float:
    """Ước tính chi phí USD theo số token vào/ra và tên model Gemini.

    Mặc định: $0.10 / 1M input tokens, $0.40 / 1M output tokens (Gemini Flash-Lite / 2.0 Flash).
    """
    inp = max(0, int(input_tokens or 0))
    out = max(0, int(output_tokens or 0))
    if inp == 0 and out == 0:
        return 0.0

    model_l = (model or "").strip().lower()
    in_rate, out_rate = DEFAULT_PRICE_PER_1M
    for needle, rates in _MODEL_PRICES_PER_1M:
        if needle in model_l:
            in_rate, out_rate = rates
            break

    cost = (inp * in_rate + out * out_rate) / 1_000_000.0
    return round(cost, 6)


def _parse_ts(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    except ValueError:
        return None


def _infer_trace_status(events: Sequence[dict[str, Any]]) -> str:
    if not events:
        return "unknown"
    last = events[-1]
    if last.get("event") == "error":
        return "failed"

    is_uc09 = any(e.get("event") == "node" or e.get("uc") == "uc09" for e in events)
    if last.get("event") == "output":
        if not is_uc09 or last.get("uc") == "uc09" or "calendar" in last:
            return "done"

    await_count = sum(
        1 for e in events if e.get("event") == "decision" and e.get("action") == "await_approval"
    )
    approval_count = sum(
        1 for e in events if e.get("event") == "decision" and e.get("action") == "approval"
    )
    if await_count > approval_count:
        return "awaiting_approval"
    return "running"


def summarize_trace(events: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Tổng hợp chỉ số vận hành (sự kiện, node, LLM, tool, token, chi phí, thời lượng) của trace."""
    node_events = [e for e in events if e.get("event") == "node"]
    node_starts = sum(1 for e in node_events if e.get("status") == "start")
    node_count = node_starts if node_starts else len(node_events)

    llm_calls = 0
    tool_calls = 0
    skill_invocations = 0
    handoffs = 0
    repairs = 0
    compactions = 0
    approvals = 0
    input_tokens = 0
    output_tokens = 0
    cost_usd = 0.0
    tool_duration_sum = 0
    timestamps: list[datetime] = []

    for e in events:
        ts = _parse_ts(e.get("ts"))
        if ts is not None:
            timestamps.append(ts)

        kind = e.get("event")
        if kind == "llm_call":
            llm_calls += 1
            in_t = max(0, int(e.get("input_tokens") or 0))
            out_t = max(0, int(e.get("output_tokens") or 0))
            input_tokens += in_t
            output_tokens += out_t
            cost_usd += estimate_cost_usd(in_t, out_t, str(e.get("model") or ""))
        elif kind == "tool_call":
            tool_calls += 1
            dur = e.get("duration_ms")
            if isinstance(dur, (int, float)) and dur > 0:
                tool_duration_sum += int(dur)
        elif kind == "skill_invocation":
            skill_invocations += 1
        elif kind == "decision":
            action = e.get("action")
            if action == "agent_handoff":
                handoffs += 1
            elif action == "repair":
                repairs += 1
            elif action == "compact":
                compactions += 1
            elif action == "approval":
                approvals += 1

    if len(timestamps) >= 2:
        duration_ms = max(0, round((max(timestamps) - min(timestamps)).total_seconds() * 1000))
    else:
        duration_ms = tool_duration_sum

    return {
        "total_events": len(events),
        "node_count": node_count,
        "llm_calls": llm_calls,
        "tool_calls": tool_calls,
        "skill_invocations": skill_invocations,
        "handoffs": handoffs,
        "repairs": repairs,
        "compactions": compactions,
        "approvals": approvals,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "estimated_cost_usd": round(cost_usd, 6),
        "duration_ms": duration_ms,
        "status": _infer_trace_status(events),
    }


def _find_sentence_for_citation(text: str, n: Any) -> str | None:
    if not text or n is None:
        return None
    marker = f"[{n}]"
    if marker not in text:
        return None
    for block in re.split(r"\n\s*\n", text):
        cleaned = _INLINE_MD_RE.sub("", block).strip()
        if marker not in cleaned:
            continue
        for line in cleaned.splitlines():
            line_s = line.strip()
            if marker not in line_s:
                continue
            # Với bảng Markdown, tách theo từng ô để lấy đúng câu chứa [n]
            segments = (
                [c.strip() for c in line_s.strip("|").split("|")]
                if line_s.startswith("|")
                else [line_s]
            )
            for seg in segments:
                if marker not in seg:
                    continue
                for sent in _SENTENCE_SPLIT_RE.split(seg):
                    if marker in sent:
                        return sent.strip()
                return seg.strip()
    return None


def _as_dict(item: Any) -> dict[str, Any]:
    if hasattr(item, "model_dump"):
        return item.model_dump()
    return dict(item) if isinstance(item, dict) else {}


def _extract_citations_from_events(
    events: Sequence[dict[str, Any]],
) -> list[tuple[dict[str, Any], str]]:
    """Trích cặp (citation_dict, source_text) từ sự kiện output mới nhất (hoặc await_approval)."""
    # 1. UC-09 output cuối có dict `articles`
    for e in reversed(events):
        if e.get("event") == "output" and isinstance(e.get("articles"), dict) and e["articles"]:
            pairs: list[tuple[dict[str, Any], str]] = []
            for art in e["articles"].values():
                if not isinstance(art, dict):
                    continue
                md = str(art.get("markdown") or "")
                for cit in art.get("citations") or []:
                    pairs.append((_as_dict(cit), md))
            if pairs:
                return pairs

    # 2. UC-03 / revise_uc03: lấy output `article` mới nhất
    for e in reversed(events):
        if e.get("event") == "output" and isinstance(e.get("article"), dict):
            art = e["article"]
            md = str(art.get("markdown") or "")
            return [(_as_dict(cit), md) for cit in (art.get("citations") or [])]

    # 3. UC-02: lấy output `report.answers[].citations` mới nhất
    for e in reversed(events):
        if (
            e.get("event") == "output"
            and isinstance(e.get("report"), dict)
            and isinstance(e["report"].get("answers"), list)
        ):
            pairs = []
            for ans in e["report"]["answers"]:
                if not isinstance(ans, dict):
                    continue
                ans_text = str(ans.get("answer") or "")
                for cit in ans.get("citations") or []:
                    pairs.append((_as_dict(cit), ans_text))
            return pairs

    # 4. UC-09 đang tạm dừng chờ duyệt (chưa có output cuối)
    for e in reversed(events):
        if (
            e.get("event") == "decision"
            and e.get("action") == "await_approval"
            and isinstance(e.get("article"), dict)
        ):
            art = e["article"]
            md = str(art.get("markdown") or "")
            return [(_as_dict(cit), md) for cit in (art.get("citations") or [])]

    # 5. UC-04: fallback sang evidence trong ClaimReport nếu có
    for e in reversed(events):
        if (
            e.get("event") == "output"
            and isinstance(e.get("report"), dict)
            and isinstance(e["report"].get("claims"), list)
        ):
            pairs = []
            idx = 1
            for claim in e["report"]["claims"]:
                if not isinstance(claim, dict):
                    continue
                claim_text = str(claim.get("claim") or "")
                for ev in claim.get("evidence") or []:
                    if not isinstance(ev, dict):
                        continue
                    pairs.append(
                        (
                            {
                                "n": idx,
                                "chunk_id": ev.get("chunk_id") or "",
                                "url": ev.get("url") or "",
                                "quote": ev.get("quote") or "",
                            },
                            claim_text,
                        )
                    )
                    idx += 1
            return pairs

    return []


def _norm_ws(text: str) -> str:
    return " ".join(text.split()).casefold()


def trace_citation_lineage(
    events: Sequence[dict[str, Any]],
    citations: Sequence[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Tra ngược trích dẫn [n] về chunk nguồn và lời gọi tool (kb_search/kb_ingest/fetch_url).

    Quét trên toàn bộ lịch sử `tool_call` của run để giữ nguyên mạch truy xuất ngay cả khi
    bài viết trải qua nhiều vòng `revise_uc03` (Luật cứng 9 & mục 4.4).
    """
    kb_search_by_chunk: dict[str, dict[str, Any]] = {}
    kb_search_by_url: dict[str, dict[str, Any]] = {}
    kb_ingest_by_url: dict[str, dict[str, Any]] = {}
    fetch_url_by_url: dict[str, list[dict[str, Any]]] = {}

    for e in events:
        if e.get("event") != "tool_call" or e.get("ok") is False:
            continue
        name = e.get("name")
        data = e.get("data") if isinstance(e.get("data"), dict) else {}
        args = e.get("args") if isinstance(e.get("args"), dict) else {}

        if name == "kb_search":
            for hit in data.get("results") or []:
                if not isinstance(hit, dict):
                    continue
                cid = str(hit.get("id") or hit.get("chunk_id") or "").strip()
                url = str(hit.get("url") or "").strip()
                if cid and cid not in kb_search_by_chunk:
                    kb_search_by_chunk[cid] = e
                if url and url not in kb_search_by_url:
                    kb_search_by_url[url] = e
        elif name == "kb_ingest":
            chunks_n = int(data.get("chunks") or 0)
            susp_n = int(data.get("suspicious") or 0)
            is_dup = bool(data.get("duplicate"))
            # Bỏ qua trang bẫy (toàn bộ chunk suspicious) hoặc trang không nạp được chunk nào
            if (chunks_n > 0 and susp_n >= chunks_n) or (chunks_n == 0 and not is_dup):
                continue
            url = str(data.get("url") or args.get("url") or "").strip()
            if url and url not in kb_ingest_by_url:
                kb_ingest_by_url[url] = e
        elif name == "fetch_url":
            for candidate_url in (data.get("url"), data.get("final_url"), args.get("url")):
                u = str(candidate_url or "").strip()
                if u:
                    fetch_url_by_url.setdefault(u, []).append(e)

    if citations is not None:
        fallback_md = ""
        for e in reversed(events):
            if e.get("event") == "output" and isinstance(e.get("article"), dict):
                fallback_md = str(e["article"].get("markdown") or "")
                break
        pairs = [(_as_dict(c), fallback_md) for c in citations]
    else:
        pairs = _extract_citations_from_events(events)

    lineage: list[dict[str, Any]] = []
    for cit, source_text in pairs:
        n = cit.get("n")
        chunk_id = str(cit.get("chunk_id") or "").strip()
        url = str(cit.get("url") or "").strip()
        quote = str(cit.get("quote") or "")

        matched: dict[str, Any] | None = None
        if chunk_id:
            matched = kb_search_by_chunk.get(chunk_id)
            if matched is None and url and url not in kb_search_by_url:
                matched = kb_ingest_by_url.get(url)
        elif url:
            matched = kb_search_by_url.get(url) or kb_ingest_by_url.get(url)
            if matched is None and url in fetch_url_by_url:
                q_norm = _norm_ws(quote)
                for fe in fetch_url_by_url[url]:
                    fdata = fe.get("data") if isinstance(fe.get("data"), dict) else {}
                    ftext = str(fdata.get("text") or "")
                    if not q_norm or not ftext or q_norm in _norm_ws(ftext):
                        matched = fe
                        break

        sentence = _find_sentence_for_citation(source_text, n)
        if (
            sentence is None
            and source_text
            and f"[{n}]" not in source_text
            and cit.get("n") is not None
        ):
            # UC-04 claim text không chứa [n], dùng chính text claim nếu không phải bài dài
            if "\n" not in source_text and len(source_text) <= 400:
                sentence = source_text.strip() or None

        lineage.append(
            {
                "n": n,
                "chunk_id": chunk_id,
                "url": url,
                "quote": quote,
                "sentence": sentence,
                "tool_name": matched.get("name") if matched else None,
                "tool_ts": matched.get("ts") if matched else None,
                "tool_args": matched.get("args") if matched else None,
                "tool_duration_ms": matched.get("duration_ms") if matched else None,
                "verified": matched is not None,
            }
        )

    return lineage
