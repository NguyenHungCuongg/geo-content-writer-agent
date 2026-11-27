# Phase 3 Task 6 (App & Observability: Trình xem Trace, Tra ngược trích dẫn, UI Bộ nhớ & Eval) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Hoàn thiện lớp Observability & Web App cho Phase 3: tính chi phí USD ước tính, tóm tắt trace và tra ngược trích dẫn câu `[n]` → chunk nguồn → lời gọi tool (`agent/trace.py`); bổ sung REST API `GET /runs/{run_id}/trace`, CRUD `/brand-memory` có lọc PII (`422`) và `GET /evals/latest` có bảng so sánh regression (`app/backend/main.py`); xây dựng giao diện `TraceInspector`, `BrandMemoryPanel` và `EvalDashboard` theo hệ thiết kế Vantage (`app/frontend/src/`).

**Architecture:** `agent/trace.py` bổ sung 3 hàm thuần deterministic (`estimate_cost_usd`, `summarize_trace`, `trace_citation_lineage`) hoạt động trên mọi chuỗi sự kiện JSONL của UC-01..09 (kể cả bài đã qua `revise_uc03` nhiều vòng). `app/backend/main.py` nối `agent.trace` và `agent.memory` (`PgBrandMemoryStore` khi có Postgres, fallback `InMemoryBrandMemoryStore` theo `_traces_dir()/brand_memory.json`) vào FastAPI, truyền `memory_store` vào các đường chạy LangGraph UC-09, và đọc các file report trong `evals/results/` cho `GET /evals/latest` (ưu tiên `evals.run.compare_reports` nếu đã có từ Task 5, ngược lại dùng hàm tính delta tương thích ngược). Frontend React + Vite cập nhật proxy cho `/brand-memory` và `/evals`, thêm các component độc lập `TraceInspector.tsx`, `BrandMemoryPanel.tsx`, `EvalDashboard.tsx` và gắn vào `App.tsx` với style Vantage trong `index.css`.

**Tech Stack:** Python 3.12, FastAPI, Pydantic v2, psycopg 3, React 19, TypeScript, Vite, oxlint, pytest, ruff.

**Spec:** [docs/roadmap/phase-3.md](../../roadmap/phase-3.md) mục "Task 6: App & Observability — Trình xem Trace, Tra ngược trích dẫn, UI Bộ nhớ thương hiệu & Dashboard Eval" (Ticket [#51](https://github.com/se373agenticengineering/nhom-08/issues/51)), [docs/decisions.md](../../decisions.md) (D-22..D-25), và [docs/guide/geo-content-writer-agent-requirement.md](../../guide/geo-content-writer-agent-requirement.md) mục 4.4, 5, 6.2-6.3.

## Global Constraints

- Không sửa các file thuộc sở hữu của UC khác trong `.github/CODEOWNERS` (`agent/uc01..04.py`, `agent/article.py`, `agent/claims.py`, `agent/kb.py`, `evals/run.py`, ...).
- Giữ tương thích ngược 100% với các route hiện có trong `app/backend/main.py` và các test cũ trong `tests/test_trace.py`, `tests/test_app.py`.
- Mọi kiểm tra đường dẫn `run_id` trên `/runs/{run_id}/trace` dùng `RUN_ID_PATTERN` chống path traversal; tham số tên file trên `/evals/latest` chỉ nhận tên file phẳng (`Path(name).name == name`) bên trong `EVALS_RESULTS_DIR`.
- Mọi thao tác ghi `/brand-memory` (`POST`, `PUT`) qua `BrandMemoryStore.put` → `check_no_pii`; lỗi `PIIError` trả HTTP `422` kèm chi tiết vi phạm.
- Mọi file đọc/ghi dùng `encoding="utf-8"`.
- `pytest` không gọi mạng, chạy xanh cả khi có và không có Postgres local.
- Làm việc trên nhánh `feature/p3-task6-app-observability` tách từ `main`. Trước khi `git push`, tạo hoặc merge PR phải hỏi người dùng và chờ đồng ý (AGENTS.md).

## Review Focus

1. **Tra ngược trích dẫn bị đứt sau `revise_uc03` (Lỗi dễ bị bỏ sót số 5):** `trace_citation_lineage` phải quét TOÀN BỘ sự kiện `tool_call` (`kb_search`, `kb_ingest`) của run (không chỉ các tool call sau `revise=True`), lấy danh sách citation từ bản `output` mới nhất, đồng thời KHÔNG gán nhầm `verified=True` khi `chunk_id` không có trong kết quả `kb_search` hay `kb_ingest`.
2. **Đóng kết nối Postgres sạch trong FastAPI:** `get_brand_memory_store()` dùng generator dependency `yield` + `finally: conn.close()`, và các tác vụ nền UC-09 mở/đóng store an toàn để không rò rỉ connection.
3. **An toàn đường dẫn và dữ liệu rỗng cho `/evals/latest`:** `evals/results/*.json` nằm trong `.gitignore`, nên trên máy mới clone thư mục có thể rỗng; `/evals/latest` phải trả `200` với `available: false`, không ném `500`, và chặn path traversal trên query params `?file=` / `?baseline=`.
4. **Oxlint sạch ở frontend:** Tránh cảnh báo `react(set-state-in-effect)` và `react(only-export-components)` trong các component mới; `npm run lint` (0 errors) và `npm run build` đều xanh.
5. **Proxy dev của Vite:** `app/frontend/vite.config.ts` phải proxy `/runs`, `/brand-memory`, `/evals` sang `http://localhost:8000` để UI mới hoạt động thật khi chạy `npm run dev`.

---

### Task 1: Observability & Tra ngược trích dẫn trong `agent/trace.py`

**Files:**
- Modify: `agent/trace.py`
- Modify: `tests/test_trace.py`

**Interfaces:**
- Consumes: chuỗi sự kiện `events: Sequence[dict]` định dạng JSONL của `Tracer` (`input`, `node`, `llm_call`, `tool_call`, `skill_invocation`, `decision`, `error`, `output`).
- Produces, trong `agent/trace.py`:
  - `estimate_cost_usd(input_tokens: int, output_tokens: int, model: str = "") -> float`: mặc định `$0.10 / 1M` input tokens và `$0.40 / 1M` output tokens; phân biệt thêm `gemini-2.5-flash` và `gemini-*-pro`.
  - `summarize_trace(events: Sequence[dict]) -> dict`: trả `{total_events, node_count, llm_calls, tool_calls, skill_invocations, handoffs, repairs, compactions, approvals, input_tokens, output_tokens, total_tokens, estimated_cost_usd, duration_ms, status}`.
  - `trace_citation_lineage(events: Sequence[dict], citations: Sequence[dict] | None = None) -> list[dict]`: trả danh sách `{n, chunk_id, url, quote, sentence, tool_name, tool_ts, tool_args, tool_duration_ms, verified}`.

- [ ] **Step 1: Viết các unit test thất bại trong `tests/test_trace.py`**
  - `test_estimate_cost_usd_default_and_models`
  - `test_summarize_trace_counts_tokens_cost_handoffs_and_status`
  - `test_trace_citation_lineage_links_sentence_to_tool_call` (bao gồm bài đi qua `run_uc03` → `revise_uc03` giữ citation cũ, `kb_ingest` fallback theo URL, và citation bịa trả `verified=False`)
  - `test_trace_citation_lineage_handles_uc02_and_uc09_outputs`
- [ ] **Step 2: Chạy `pytest tests/test_trace.py -v` và xác nhận FAIL đúng lý do (`ImportError`)**
  - Expected: `ImportError: cannot import name 'estimate_cost_usd' from 'agent.trace'`
- [ ] **Step 3: Cài đặt `estimate_cost_usd`, `summarize_trace`, `trace_citation_lineage` trong `agent/trace.py`**
- [ ] **Step 4: Chạy `pytest tests/test_trace.py -v` và `ruff check agent/trace.py tests/test_trace.py`**
  - Expected: tất cả tests trong `tests/test_trace.py` PASS, `ruff` 0 lỗi.
- [ ] **Step 5: Commit `feat(trace): add cost estimation, trace summary, and citation lineage (#51)`**

---

### Task 2: REST API `/runs/{run_id}/trace`, CRUD `/brand-memory` và `/evals/latest` trong `app/backend/main.py`

**Files:**
- Modify: `app/backend/main.py`
- Modify: `tests/test_app.py`

**Interfaces:**
- Consumes: `estimate_cost_usd`, `summarize_trace`, `trace_citation_lineage` (`agent/trace.py`); `BrandMemoryStore`, `InMemoryBrandMemoryStore`, `PgBrandMemoryStore`, `BrandMemoryItem`, `MemoryCategory`, `DEFAULT_TTL_DAYS`, `PIIError` (`agent/memory.py`); report JSON trong `evals/results/`.
- Produces, trong `app/backend/main.py`:
  - `EVALS_RESULTS_DIR: Path`
  - `get_brand_memory_store()` dependency + truyền `memory_store` vào `build_graph(...)` ở các route UC-09.
  - `GET /runs/{run_id}/trace` → `200 {run_id, uc, status, summary, events, citation_lineage}` (404 khi không có, 422 khi sai định dạng `run_id`).
  - `GET /brand-memory` → `200 list[BrandMemoryItem]` (hỗ trợ `?category=`).
  - `POST /brand-memory` body `{category, key, value, ttl_days?}` → `201 BrandMemoryItem` (`PIIError` → `422`).
  - `PUT /brand-memory/{item_id}` body `{category, key, value, ttl_days?}` → `200 BrandMemoryItem` (`404` khi không tồn tại; `PIIError` → `422`).
  - `DELETE /brand-memory/{item_id}` → `200 {"deleted": item_id}` (`404` khi không tồn tại).
  - `GET /evals/latest` (tuỳ chọn `?file=&baseline=`) → `200 {available, filename, report, baseline_filename, baseline, regression, available_reports}`.

- [ ] **Step 1: Viết các test thất bại trong `tests/test_app.py`**
  - `test_get_run_trace_returns_summary_and_lineage`
  - `test_get_run_trace_unknown_and_malformed_run_id`
  - `test_brand_memory_api_crud_and_pii_rejection`
  - `test_get_evals_latest_returns_report_and_regression`
- [ ] **Step 2: Chạy `pytest tests/test_app.py -v -k "trace or brand_memory or evals_latest"` và xác nhận FAIL**
  - Expected: `404 Not Found` trên các route mới chưa tồn tại.
- [ ] **Step 3: Cài đặt các route và helper trong `app/backend/main.py`**
- [ ] **Step 4: Chạy `pytest tests/test_app.py tests/test_trace.py -v` và `ruff check app/backend/main.py tests/test_app.py`**
  - Expected: toàn bộ test PASS, `ruff` 0 lỗi.
- [ ] **Step 5: Commit `feat(app): add trace inspector, brand memory CRUD, and evals API routes (#51)`**

---

### Task 3: Frontend API Client, Vite Proxy & Các Component Mới (`TraceInspector`, `BrandMemoryPanel`, `EvalDashboard`)

**Files:**
- Modify: `app/frontend/vite.config.ts`
- Modify: `app/frontend/src/api.ts`
- Modify: `app/frontend/src/Icons.tsx`
- Create: `app/frontend/src/TraceInspector.tsx`
- Create: `app/frontend/src/BrandMemoryPanel.tsx`
- Create: `app/frontend/src/EvalDashboard.tsx`

**Interfaces:**
- Consumes: `GET /runs/{run_id}/trace`, `GET/POST/PUT/DELETE /brand-memory`, `GET /evals/latest`.
- Produces:
  - `api.ts`: types và hàm gọi `fetchRunTrace`, `fetchBrandMemories`, `createBrandMemory`, `updateBrandMemory`, `deleteBrandMemory`, `fetchLatestEval`.
  - `TraceInspector.tsx`: `export function TraceInspector({ runId, onClose? })` — hiển thị thống kê run (`summary`: token, chi phí USD, vòng sửa, handoff), bộ lọc sự kiện theo loại + tìm kiếm, xem JSON tham số/kết quả tool, và bảng **Tra ngược trích dẫn (Câu `[n]` → Chunk nguồn → Lời gọi Tool)**.
  - `BrandMemoryPanel.tsx`: `export function BrandMemoryPanel({ refreshKey? })` — hiển thị quy định lưu giữ (TTL 90 ngày, không lưu PII), danh sách mục bộ nhớ, lọc theo danh mục, form thêm/sửa kèm cảnh báo PII, và nút xoá.
  - `EvalDashboard.tsx`: `export function EvalDashboard()` — hiển thị tổng quan eval (5 UC + 7 case tấn công), chi tiết case tấn công (`blocked_by`, `mitigation`), bộ chọn report, và bảng so sánh Regression (Baseline vs Hiện tại).

- [ ] **Step 1: Cập nhật `app/frontend/vite.config.ts` (proxy `/brand-memory`, `/evals`) và `app/frontend/src/api.ts` + `Icons.tsx`**
- [ ] **Step 2: Tạo `TraceInspector.tsx`, `BrandMemoryPanel.tsx`, `EvalDashboard.tsx`**
- [ ] **Step 3: Chạy `cd app/frontend && npm run lint && npm run build`**
  - Expected: `oxlint` 0 errors (không có warning mới trên 3 component mới), `tsc -b && vite build` exit 0.
- [ ] **Step 4: Commit `feat(frontend): add TraceInspector, BrandMemoryPanel, and EvalDashboard components (#51)`**

---

### Task 4: Tích hợp vào `App.tsx`, Style Vantage (`index.css`), Cập nhật Roadmap & Kiểm tra Tổng thể

**Files:**
- Modify: `app/frontend/src/App.tsx`
- Modify: `app/frontend/src/index.css`
- Modify: `docs/roadmap/phase-3.md`

**Interfaces:**
- Consumes: `TraceInspector`, `BrandMemoryPanel`, `EvalDashboard` (Task 3).
- Produces:
  - Tab **Eval & Regression** trên thanh điều hướng `App.tsx`.
  - Nút **Xem Trace** cho từng run trong tab **Lịch sử Run** và cho phiên đang chạy/đã xong ở UC-01..UC-09, mở `TraceInspector`.
  - `BrandMemoryPanel` gắn trực tiếp trong tab `UC-09` (tự làm mới sau khi gửi duyệt bài).
  - Bổ sung hiển thị `describeEvent` cho các sự kiện Phase 3 (`agent_handoff`, `permission_denied`, `brand_memory_loaded`, `brand_memory_saved`, `brand_memory_rejected_pii`, `refuse_manipulation`, `block_malicious_skill`).
  - Style Vantage đầy đủ cho các panel mới trong `index.css`.
  - Cập nhật DoD và bảng tiến độ Task 6 trong `docs/roadmap/phase-3.md`.

- [ ] **Step 1: Cập nhật `app/frontend/src/App.tsx` và `app/frontend/src/index.css`**
- [ ] **Step 2: Chạy `cd app/frontend && npm run lint && npm run build`**
  - Expected: `oxlint` 0 errors, `tsc -b && vite build` exit 0.
- [ ] **Step 3: Cập nhật `docs/roadmap/phase-3.md` (tick đủ 4 ô DoD Task 6 và cập nhật trạng thái `✅`)**
- [ ] **Step 4: Chạy toàn bộ bộ kiểm tra (`ruff check .`, `pytest`, `cd app/frontend && npm run lint && npm run build`)**
  - Expected: tất cả xanh 100%, 0 lỗi.
- [ ] **Step 5: Commit `feat(frontend): integrate TraceInspector, BrandMemoryPanel, and EvalDashboard in App (#51)`**
