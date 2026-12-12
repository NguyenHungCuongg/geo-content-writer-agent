# Skyveil Studio — Business-Workflow UI Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tái cấu trúc toàn bộ giao diện web Skyveil từ dạng console chia tab theo mã kỹ thuật (`UC-01..UC-09`) sang ứng dụng quản trị nội dung GEO cho doanh nghiệp chia theo nghiệp vụ thực tế (**Tổng quan**, **Thương hiệu**, **Nghiên cứu**, **Soạn bài**, **Kế hoạch & Duyệt bài**, **Nhật ký hoạt động**, **Chất lượng & An toàn**, **Cấu hình**), trong khi giữ nguyên 100% chức năng, API và tiêu chí chấm điểm của 5 UC chính (`UC-01, 02, 03, 04, 09`) phủ đủ `K1–K8`.

**Architecture:** Thay thanh top-nav 7 tab dark-mode bằng kiến trúc **App Shell dạng Light Editorial SaaS** (Sidebar trái nhóm theo 3 phân khu kiểu VietCite Studio + Topbar breadcrumb & trạng thái phiên chạy + không gian Soạn bài 2 cột kiểu Folia gộp Writer & Fact-checker). Tách `App.tsx` (1.220 dòng) thành `WorkspaceContext` quản lý luồng SSE bền vững theo từng nghiệp vụ và handoff 1-click giữa các bước, 8 trang nghiệp vụ độc lập trong `src/pages/`, giữ nguyên các panel kết quả cốt lõi của từng UC để bảo toàn kiểm chứng rubric & CODEOWNERS. Bổ sung đúng 1 endpoint read-only `GET /workspace/config` (tương thích ngược hoàn toàn) để nạp Brand Kit và Allowlist từ YAML thật.

**Tech Stack:** React 19 + TypeScript 6 + Vite 8 + CSS custom properties (zero extra npm dependencies), Node 24 (`node --test` cho unit test logic thuần + `oxlint` + `tsc -b`), FastAPI + PyYAML + `pytest` + `ruff`.

**Spec:** User request & reference mockups (Image 1: current Skyveil UC tabs; Image 2: VietCite Studio grouped workflow sidebar; Image 3: Folia editorial split studio) + [AGENTS.md](../../../AGENTS.md) + [docs/guide/rubic-final-project.md](../../guide/rubic-final-project.md) (mục 3 Phần mềm) + [docs/roadmap/phase-3.md](../../roadmap/phase-3.md) (Task 6).

---

## Global Constraints

- **Tương thích ngược backend 100%:** Giữ nguyên toàn bộ route hiện có (`/runs/uc01..uc09`, `/runs/{id}/events`, `/runs/{id}/approval`, `/runs/{id}/resume`, `/runs/{id}/trace`, `/runs`, `/brand-memory*`, `/evals/latest`) và mọi test hiện có trong `tests/test_app.py`.
- **Không cài thêm npm dependency:** Giữ nguyên `app/frontend/package.json` gọn nhẹ (React 19 + Vite 8 + TypeScript + oxlint) để CI `npm ci && npm run build` chạy nhanh và ổn định.
- **Không lộ mã UC mặc định, nhưng có chế độ Demo/Chấm bài:** Giao diện mặc định dùng 100% ngôn ngữ nghiệp vụ tiếng Việt tự nhiên; cung cấp nút gạt **Hiện ánh xạ UC** ở chân sidebar (mặc định `false`, lưu trong `localStorage`) để hiện badge `UC-01..UC-09 / K1..K8` khi demo cho giảng viên / vấn đáp Vòng 3.
- **Bảo toàn mọi yêu cầu hiển thị của Phase 3 DoD:**
  - `FactCheckPanel`: giữ nguyên timeline phối hợp `Writer ↔ Fact-checker`, badge `Read-only Verifier` và danh sách tool tối thiểu.
  - `ArticleView`: giữ nguyên tô sáng câu có trích dẫn bấm được để xem URL, quote và `chunk_id`.
  - `CalendarView`: giữ nguyên bảng lịch 4 tuần, khoá duyệt khi còn claim số liệu chưa `supported` (D-15), nút Resume checkpoint, và bổ sung checkbox `save_to_memory`.
  - `BrandMemoryPanel`: giữ nguyên CRUD, cảnh báo chặn PII (HTTP 422), thông tin TTL 90 ngày.
  - `TraceInspector` & `EvalDashboard`: giữ nguyên thống kê token/USD, bảng tra ngược trích dẫn `Câu [n] → Chunk → Tool`, bảng 7 case tấn công an toàn và so sánh Regression.
- **Chất lượng code & CI:** Trước khi hoàn tất mỗi task hoặc tạo PR, `ruff check .`, `pytest`, `node --test`, `npm run lint` và `npm run build` đều phải xanh. Mọi file Python mở đọc/ghi chỉ định `encoding="utf-8"`.
- **Nhánh & quyền push:** Làm trên nhánh `feature/ui-business-workflow` tách từ `main`; hỏi người dùng trước khi `git push` hoặc tạo PR (AGENTS.md).

---

## Mapping Nghiệp vụ ↔ Use Case (Information Architecture)

| Phân khu Sidebar | Mục nghiệp vụ | Route hash | Use Case / Năng lực đảm bảo | Điểm cải tiến UX chính |
|---|---|---|---|---|
| **Không gian làm việc** | **Tổng quan** | `#overview` | Dashboard tổng hợp toàn hệ thống | KPI bài chờ duyệt, quy tắc thương hiệu, sức khoẻ eval/an toàn, nút khởi tạo nhanh |
| **Không gian làm việc** | **Thương hiệu** | `#brand` | **UC-01** (Brief & Prompt) + **UC-09** (Brand Memory CRUD) + Brand Kit | Gom toàn bộ tài sản thương hiệu vào 1 nơi; 1-click đẩy PromptSet sang Nghiên cứu / Soạn bài |
| **Không gian làm việc** | **Nghiên cứu** | `#research` | **UC-02** (RAG & Allowlist) | Nhận câu hỏi trực tiếp từ bộ prompt thương hiệu; có tab xem Danh sách nguồn tin cậy (Tier A/B/C) |
| **Không gian làm việc** | **Soạn bài** | `#studio` | **UC-03** (Writer) + **UC-04** (Fact-checker) | Bố cục 2 cột kiểu Folia; chọn PromptSet từ dropdown run gần nhất (không copy mã 32 ký tự); 1-click **Kiểm chứng sự thật** ngay trên bài vừa viết |
| **Không gian làm việc** | **Kế hoạch & Duyệt bài** | `#editorial` | **UC-09** (Lịch 4 tuần + Approval Gate + Resume) | Badge đỏ báo số bài đang chờ duyệt trên sidebar; tách rõ **Hàng chờ duyệt** và **Lịch biên tập 4 tuần**; thêm checkbox lưu phản hồi vào Bộ nhớ thương hiệu |
| **Theo dõi & cải thiện** | **Nhật ký hoạt động** | `#activity` | Trace & Observability (**K8 / HR-05**) | Gắn nhãn nghiệp vụ cho từng run, bộ lọc theo loại/trạng thái, mở lại đúng màn hình nghiệp vụ hoặc mở `TraceInspector` |
| **Theo dõi & cải thiện** | **Chất lượng & An toàn** | `#quality` | Eval, 7 case tấn công & Regression (**K7 / K8**) | Bọc `EvalDashboard` trong ngôn ngữ kiểm soát chất lượng doanh nghiệp |
| **Hệ thống** | **Cấu hình & Quy chuẩn** | `#settings` | Governance & Guardrails (**K8**) | Xem nhanh chính sách Allowlist, PII/TTL, ngưỡng 8-gram ≤ 5%, phân quyền agent & bật/tắt chế độ ánh xạ UC |

---

## Review Focus

Năm tình huống biên / lỗi dễ gặp khi người dùng thật vận hành ứng dụng, mỗi tình huống được gắn test kiểm chứng ở task sở hữu:

1. **Chuyển mục sidebar khi agent đang chạy không làm mất luồng SSE:** Nếu người dùng bấm chạy chiến dịch hoặc soạn bài rồi chuyển sang `Tổng quan` hoặc `Thương hiệu`, stream SSE phải tiếp tục chạy nền trong `WorkspaceContext` và hiển thị lại đúng tiến trình khi quay lại (Task 4).
2. **Backend tắt hoặc thiếu file YAML ở `GET /workspace/config`:** Khi `brand_kit.yaml` / `allowlist.yaml` thiếu hoặc backend trả lỗi, trang `Thương hiệu` và `Cấu hình` vẫn hiển thị gọn thông báo lỗi cục bộ và cho nhập brief thủ công, không crash màn hình trắng (Task 1, Task 5).
3. **Handoff 1-click từ Soạn bài (UC-03) sang Kiểm chứng (UC-04) giữ nguyên toàn bộ `Article`:** Khi bấm *Kiểm chứng bài viết này*, payload gửi tới `POST /runs/uc04` phải truyền đủ `outline` + `markdown` + `citations` của bài vừa sinh (không dùng `dummyArticle` rỗng), trong khi chế độ kiểm chứng bản thảo dán tay vẫn hoạt động độc lập mà không ghi đè bản thảo đang sinh (Task 6).
4. **Cổng duyệt khoá khi còn claim chặn + đồng bộ `save_to_memory`:** Khi chiến dịch dừng ở `await_approval`, badge số lượng trên sidebar `Kế hoạch & Duyệt bài` tự cập nhật; nút Duyệt bị khoá nếu còn `blocking_claims`; khi từ chối kèm bật `save_to_memory`, `BrandMemoryPanel` ở trang `Thương hiệu` tự tải lại danh sách quy tắc mới (Task 4, Task 7).
5. **Điều hướng bằng URL hash (`#studio`, `#editorial?run=...`) và reload trang:** Khi người dùng mở một run lịch sử từ `Nhật ký hoạt động` hoặc dùng nút Back/Forward của trình duyệt, app mở đúng trang nghiệp vụ tương ứng và phát lại trace từ `/runs/{id}/events`; trạng thái bật/tắt `Hiện ánh xạ UC` được giữ qua reload bằng `localStorage` (Task 2, Task 8).

---

## File Structure

### Backend & Tests (giữ tối thiểu, tương thích ngược)
- Modify: `app/backend/main.py` — thêm `GET /workspace/config` đọc `data/brand/brand_kit.yaml` & `data/allowlist.yaml` (có thể monkeypatch đường dẫn trong test).
- Modify: `tests/test_app.py` — thêm test cho `GET /workspace/config` (đủ dữ liệu + fallback khi thiếu file).

### Frontend Config & Design System
- Modify: `app/frontend/vite.config.ts` — thêm proxy `/workspace` → `http://localhost:8000`.
- Modify: `app/frontend/index.html` — cập nhật `<title>`, `<meta description>` cho Skyveil Studio, nạp font hiển thị/nội dung sắc nét hỗ trợ tiếng Việt (`Plus Jakarta Sans` hoặc `Be Vietnam Pro` + `JetBrains Mono` cho mã số/run_id).
- Modify: `app/frontend/src/tokens.css` — hệ token Light Editorial Enterprise (nền giấy ấm `#FAF9F6`, card trắng `#FFFFFF`, mực than sâu `#181A1F`, màu nhấn thương hiệu Skyveil Deep Teal/Cobalt `#0F5C6E` + semantic status pills đạt tương phản WCAG AA).
- Modify: `app/frontend/src/base.css` — tinh chỉnh typography và container cho bố cục sidebar + workspace rộng.
- Modify: `app/frontend/src/index.css` — style cho AppShell (sidebar thu gọn/mở rộng, topbar breadcrumb, badge chờ duyệt, Folia split studio, sub-tabs, KPI cards, responsive drawer trên mobile).
- Modify: `app/frontend/src/Icons.tsx` — thêm bộ icon tối giản đồng bộ stroke `1.6` (`HomeIcon`, `BrandIcon`, `BookIcon`, `PenIcon`, `ClipboardCheckIcon`, `ActivityIcon`, `SettingsIcon`, `SidebarToggleIcon`, `ArrowRightIcon`, `SparklesIcon`).

### Frontend Core Logic & Shared State
- Create: `app/frontend/src/lib/navigation.ts` — định nghĩa `PageId`, cấu trúc nhóm sidebar, ánh xạ `uc` ↔ `PageId` + nhãn nghiệp vụ tiếng Việt, parser/serializer URL hash (`#page?run=...&tab=...`).
- Create: `app/frontend/src/lib/events.ts` — tách `describeEvent()` khỏi `App.tsx`, thêm `deriveStudioStages(events)` để dựng danh sách bước trực quan kiểu Folia (`Phân tích yêu cầu`, `Nghiên cứu nguồn`, `Lập dàn ý & Viết bài`, `Kiểm chứng sự thật`, `Phê duyệt`).
- Create: `app/frontend/src/lib/navigation.test.ts` — unit test chạy trực tiếp bằng `node --test` (Node 24).
- Modify: `app/frontend/src/api.ts` — thêm type `WorkspaceConfig`, hàm `fetchWorkspaceConfig()`, và helper `loadRunOutput(runId)` (dùng chung cho load `PromptSet` / `Article` từ run lịch sử).
- Create: `app/frontend/src/state/WorkspaceContext.tsx` — React Context quản lý:
  - `page`, `subTab`, `navigate(page, opts?)` đồng bộ `window.location.hash`
  - `showUcBadges`, `setShowUcBadges` (lưu `localStorage`)
  - `config` (`WorkspaceConfig | null`), `configError`
  - `runs` (`RunSummary[]`), `pendingApprovalCount`, `refreshRuns()`
  - `streams` theo từng workflow key (`brand`, `research`, `studio_write`, `studio_check`, `editorial`) giúp SSE sống độc lập khi đổi trang
  - Handoff payloads: `sharedPromptSet`, `researchSeed`, `studioArticle`, `memoryVersion` (trigger reload `BrandMemoryPanel`)

### Shared UI Components & Pages
- Create: `app/frontend/src/components/AppShell.tsx` — Sidebar 3 nhóm (có nút thu gọn `<` như VietCite Studio + toggle `Hiện ánh xạ UC` ở chân) + Topbar breadcrumb + pill trạng thái run đang hoạt động.
- Create: `app/frontend/src/components/RunProgressRail.tsx` — Panel tiến độ tạo bài kiểu Folia (các bước trạng thái + nút mở rộng log chi tiết SSE + nút mở `TraceInspector`).
- Create: `app/frontend/src/components/UcBadge.tsx` — Badge nhỏ `UC-0X · Kx` chỉ hiển thị khi `showUcBadges === true`.
- Create: `app/frontend/src/pages/OverviewPage.tsx` — Trang Tổng quan.
- Create: `app/frontend/src/pages/BrandPage.tsx` — Trang Thương hiệu (3 sub-tabs: Phân tích Brief & Câu hỏi | Quy tắc & Bộ nhớ | Hồ sơ chuẩn Skyveil).
- Create: `app/frontend/src/pages/ResearchPage.tsx` — Trang Nghiên cứu (2 sub-tabs: Nghiên cứu nguồn tin | Nguồn tin cậy Allowlist).
- Create: `app/frontend/src/pages/StudioPage.tsx` — Trang Soạn bài kiểu Folia (chế độ Soạn bài GEO + Kiểm chứng bản thảo, 1-click Fact-check ngay trên bài vừa viết, canvas tab `Bản thảo & Trích dẫn | Kiểm chứng sự thật | Trace`).
- Create: `app/frontend/src/pages/EditorialPage.tsx` — Trang Kế hoạch & Duyệt bài (2 sub-tabs: Hàng chờ duyệt | Lịch biên tập 4 tuần).
- Create: `app/frontend/src/pages/ActivityPage.tsx` — Trang Nhật ký hoạt động (lọc theo nghiệp vụ/trạng thái, mở lại vào trang nghiệp vụ tương ứng, xem Trace).
- Create: `app/frontend/src/pages/QualityPage.tsx` — Trang Chất lượng & An toàn (bọc `EvalDashboard`).
- Create: `app/frontend/src/pages/SettingsPage.tsx` — Trang Cấu hình & Quy chuẩn (Guardrails, Allowlist, phân quyền agent, nút bật/tắt chế độ ánh xạ UC).
- Modify: `app/frontend/src/App.tsx` — rút gọn còn < 60 dòng: bọc `WorkspaceProvider`, `AppShell` và switch render 8 trang.

### Existing UC Panels (bảo toàn interface, tinh chỉnh copy nghiệp vụ)
- Modify: `app/frontend/src/CalendarView.tsx` — bỏ nhãn cứng `"UC-09"` khỏi tiêu đề chính (dùng `UcBadge`), thêm checkbox `"Lưu phản hồi vào Bộ nhớ thương hiệu (save_to_memory)"` gửi vào `ApprovalDecision`.
- Modify: `app/frontend/src/BrandMemoryPanel.tsx` — tinh chỉnh tiêu đề sang ngôn ngữ nghiệp vụ (`Quy tắc & Bộ nhớ thương hiệu`) kèm `UcBadge` tuỳ chọn.
- Modify: `app/frontend/src/FactCheckPanel.tsx` — giữ nguyên toàn bộ K6 coordination trace & badge quyền công cụ; cho phép ẩn/hiện mã `(UC-03)` / `(UC-04)` theo ngữ cảnh sạch sẽ.
- Modify: `app/frontend/src/Results.tsx` — thêm callback tuỳ chọn `onSendToResearch?(questions: string[])` và `onSendToStudio?(promptSet: PromptSet)` trên `PromptTable` để handoff 1-click.
- Modify: `app/frontend/src/TraceInspector.tsx`, `app/frontend/src/EvalDashboard.tsx`, `app/frontend/src/ArticleView.tsx` — đồng bộ style theo Light Editorial tokens (không đổi logic/schema).

---

## Tasks

### Task 1: Backend Read-Only Workspace Config API (`GET /workspace/config`)

**Files:**
- Modify: `app/backend/main.py`
- Modify: `app/frontend/vite.config.ts`
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: `data/brand/brand_kit.yaml`, `data/allowlist.yaml`
- Produces:
  - `GET /workspace/config` → HTTP 200 JSON:
    ```json
    {
      "brand_kit": { "name": "Skyveil", "tagline": "...", "about": "...", "mission": "...", "service_area": {}, "products": [], "personas": [], "brand_voice": {}, "competitors": [], "approved_claims": [], "forbidden_claims": [] },
      "default_brief": "...",
      "default_topics": ["sơn chống nóng mái tôn"],
      "allowlist": { "A": ["moc.gov.vn", ...], "B": ["vnexpress.net", ...], "C": ["..."] },
      "governance": {
        "max_ngram_similarity": 0.05,
        "memory_ttl_days": 90,
        "pii_blocked": true,
        "approval_locks_unverified_numbers": true,
        "fact_checker_tools": ["kb_search", "web_search", "fetch_url"]
      }
    }
    ```
  - Module constants `BRAND_KIT_PATH: Path` và `ALLOWLIST_PATH: Path` trong `app/backend/main.py` để test monkeypatch sạch sẽ.

- [ ] **Step 1: Write failing backend tests in `tests/test_app.py`**

```python
def test_workspace_config_returns_brand_kit_and_allowlist():
    resp = client.get("/workspace/config")
    assert resp.status_code == 200
    body = resp.json()
    assert body["brand_kit"]["name"] == "Skyveil"
    assert len(body["brand_kit"]["products"]) >= 1
    assert "moc.gov.vn" in body["allowlist"]["A"]
    assert "vnexpress.net" in body["allowlist"]["B"]
    assert body["default_brief"]
    assert body["governance"]["memory_ttl_days"] == 90
    assert body["governance"]["fact_checker_tools"] == ["kb_search", "web_search", "fetch_url"]


def test_workspace_config_handles_missing_yaml_gracefully(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "BRAND_KIT_PATH", tmp_path / "missing_brand.yaml")
    monkeypatch.setattr(main, "ALLOWLIST_PATH", tmp_path / "missing_allowlist.yaml")
    resp = client.get("/workspace/config")
    assert resp.status_code == 200
    body = resp.json()
    assert body["brand_kit"] is None
    assert body["allowlist"] == {"A": [], "B": [], "C": []}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_app.py -k workspace_config -v`
Expected: FAIL with 404 Not Found.

- [ ] **Step 3: Implement `GET /workspace/config` in `app/backend/main.py` and add proxy in `app/frontend/vite.config.ts`**

- Trong `app/backend/main.py`: khai báo `BRAND_KIT_PATH` (`Path(__file__).resolve().parents[2] / "data" / "brand" / "brand_kit.yaml"`) và `ALLOWLIST_PATH` (`.../data/allowlist.yaml`). Đọc bằng `yaml.safe_load(path.read_text(encoding="utf-8"))` bọc `try/except (OSError, yaml.YAMLError)`. Tự dựng `default_brief` từ `name`, `about`, `service_area`, tên các `products`, `brand_voice.tone` khi `brand_kit` tồn tại (fallback chuỗi ngắn về Skyveil nếu thiếu file). Gom `allowlist["domains"]` theo 3 khóa `"A"`, `"B"`, `"C"` đã sắp xếp alphabet.
- Trong `app/frontend/vite.config.ts`: thêm `'/workspace': 'http://localhost:8000'` vào `server.proxy`.

- [ ] **Step 4: Run backend tests and linter**

Run: `pytest tests/test_app.py -v; ruff check app/backend/main.py tests/test_app.py`
Expected: All tests in `tests/test_app.py` PASS, `ruff` 0 errors.

- [ ] **Step 5: Commit**

```bash
git add app/backend/main.py app/frontend/vite.config.ts tests/test_app.py
git commit -m "feat(backend): add read-only GET /workspace/config for enterprise UI"
```

---

### Task 2: Navigation, UC-to-Business Mapping & Agent Stage Helpers

**Files:**
- Create: `app/frontend/src/lib/navigation.ts`
- Create: `app/frontend/src/lib/events.ts`
- Test: `app/frontend/src/lib/navigation.test.ts`

**Interfaces:**
- Produces in `app/frontend/src/lib/navigation.ts`:
  - `type PageId = 'overview' | 'brand' | 'research' | 'studio' | 'editorial' | 'activity' | 'quality' | 'settings'`
  - `type NavGroup = 'workspace' | 'monitor' | 'system'`
  - `type NavItem = { id: PageId; group: NavGroup; label: string; title: string; lead: string; breadcrumb: string; ucTags: string[] }`
  - `NAV_ITEMS: readonly NavItem[]` & `NAV_GROUP_LABELS: Record<NavGroup, string>`
  - `UC_BUSINESS_META: Record<string, { label: string; page: PageId; subTab?: string; badge: string }>` (ánh xạ `uc01` → `brand/brief`, `uc02` → `research/run`, `uc03` → `studio/write`, `uc04` → `studio/check`, `uc09` → `editorial/calendar`)
  - `parseHashRoute(hash: string): { page: PageId; subTab: string | null; runId: string | null }`
  - `formatHashRoute(page: PageId, opts?: { subTab?: string | null; runId?: string | null }): string`
  - `countPendingApprovals(runs: Array<{ uc: string; status: string }>): number`
- Produces in `app/frontend/src/lib/events.ts`:
  - `type StageStatus = 'pending' | 'active' | 'done' | 'warning' | 'error'`
  - `type ProgressStage = { id: string; label: string; detail: string; status: StageStatus }`
  - `type EventMeta = { text: string; tone: 'neutral' | 'info' | 'warning' | 'error' | 'success'; kind: string }`
  - `describeEventMeta(e: TraceEvent): EventMeta` (pure function không phụ thuộc JSX, để test được bằng `node --test`)
  - `deriveProgressStages(workflow: 'brand' | 'research' | 'studio_write' | 'studio_check' | 'editorial', events: TraceEvent[], runStatus: string): ProgressStage[]`

- [ ] **Step 1: Write failing unit tests in `app/frontend/src/lib/navigation.test.ts`**

```ts
import assert from 'node:assert/strict'
import test from 'node:test'
import {
  countPendingApprovals,
  formatHashRoute,
  parseHashRoute,
  UC_BUSINESS_META,
} from './navigation.ts'
import { deriveProgressStages, describeEventMeta } from './events.ts'

test('parseHashRoute falls back to overview on unknown hash', () => {
  assert.deepEqual(parseHashRoute(''), { page: 'overview', subTab: null, runId: null })
  assert.deepEqual(parseHashRoute('#unknown'), { page: 'overview', subTab: null, runId: null })
})

test('formatHashRoute and parseHashRoute round-trip page, subTab and runId', () => {
  const hash = formatHashRoute('editorial', { subTab: 'approvals', runId: 'a'.repeat(32) })
  assert.equal(hash, `#editorial?tab=approvals&run=${'a'.repeat(32)}`)
  assert.deepEqual(parseHashRoute(hash), {
    page: 'editorial',
    subTab: 'approvals',
    runId: 'a'.repeat(32),
  })
})

test('UC_BUSINESS_META maps all 5 UCs to business pages', () => {
  assert.equal(UC_BUSINESS_META.uc01.page, 'brand')
  assert.equal(UC_BUSINESS_META.uc02.page, 'research')
  assert.equal(UC_BUSINESS_META.uc03.page, 'studio')
  assert.equal(UC_BUSINESS_META.uc04.page, 'studio')
  assert.equal(UC_BUSINESS_META.uc09.page, 'editorial')
})

test('countPendingApprovals counts only uc09 awaiting_approval runs', () => {
  assert.equal(
    countPendingApprovals([
      { uc: 'uc09', status: 'awaiting_approval' },
      { uc: 'uc09', status: 'done' },
      { uc: 'uc03', status: 'awaiting_approval' },
    ]),
    1,
  )
})

test('deriveProgressStages tracks studio_write outline and article completion', () => {
  const stages = deriveProgressStages(
    'studio_write',
    [
      { ts: 't0', run_id: 'r1', event: 'input', topic: 'mái tôn', prompts: [{}] },
      { ts: 't1', run_id: 'r1', event: 'decision', action: 'outline_ready', h2: ['A', 'B'] },
      { ts: 't2', run_id: 'r1', event: 'output', article: { citations: [{ n: 1 }] } },
    ],
    'done',
  )
  assert.ok(stages.every((s) => s.status === 'done'))
})

test('describeEventMeta formats await_approval without UC jargon', () => {
  const meta = describeEventMeta({
    ts: 't0',
    run_id: 'r1',
    event: 'decision',
    action: 'await_approval',
    item_id: 'art-01',
    title: 'Sơn chống nóng',
    blocking: 2,
  })
  assert.equal(meta.tone, 'warning')
  assert.match(meta.text, /art-01/)
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `node --test app/frontend/src/lib/navigation.test.ts`
Expected: FAIL with module not found.

- [ ] **Step 3: Implement `navigation.ts` and `events.ts`**

- Implement `navigation.ts` với đủ 8 mục `NAV_ITEMS` phân 3 nhóm (`workspace`, `monitor`, `system`), `UC_BUSINESS_META`, `parseHashRoute`, `formatHashRoute`, `countPendingApprovals`. Lưu ý dùng `import type` cho type-only imports để Node 24 native TS stripping chạy mượt không cần bundler.
- Implement `events.ts` với `describeEventMeta` (phủ toàn bộ các event hiện có trong `App.tsx:111-317` nhưng biên tập ngôn ngữ tiếng Việt thân thiện với doanh nghiệp) và `deriveProgressStages` cho 5 workflow (`brand`, `research`, `studio_write`, `studio_check`, `editorial`).

- [ ] **Step 4: Run unit tests**

Run: `node --test app/frontend/src/lib/navigation.test.ts`
Expected: 6/6 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add app/frontend/src/lib/navigation.ts app/frontend/src/lib/events.ts app/frontend/src/lib/navigation.test.ts
git commit -m "feat(frontend): add business-workflow navigation mapping and stage progress helpers"
```

---

### Task 3: Light Editorial Enterprise Design System & Icons

**Files:**
- Modify: `app/frontend/index.html`
- Modify: `app/frontend/src/tokens.css`
- Modify: `app/frontend/src/base.css`
- Modify: `app/frontend/src/index.css`
- Modify: `app/frontend/src/Icons.tsx`

**Interfaces:**
- Consumes: CSS tokens and layout class names used by existing panels (`ArticleView`, `FactCheckPanel`, `CalendarView`, `BrandMemoryPanel`, `TraceInspector`, `EvalDashboard`, `Results`).
- Produces:
  - Light Editorial Enterprise token palette trong `tokens.css`:
    - Surface: `--color-paper: #FAF9F6` (nền tổng thể ấm nhẹ kiểu Folia/VietCite), `--color-paper-2: #FFFFFF` (card/sidebar), `--color-paper-3: #F2F0EB` (subtle surface/hover/code)
    - Ink: `--color-ink: #171A1F`, `--color-ink-2: #3F4652`, `--color-muted: #697282`
    - Borders: `--color-rule: #E6E3DC`, `--color-rule-2: #D4CFC4`
    - Brand Accent (Skyveil Cooling Architectural Teal): `--color-accent: #0F5C6E`, `--color-accent-hi: #0B4755`, `--color-accent-soft: #E8F3F5`, `--color-accent-ink: #FFFFFF`
    - Semantic tones (light-mode accessible ≥ 4.5:1): success (`#166534` on `#ECFDF3`), warning (`#9A3412` on `#FFF7ED`), error (`#B91C1C` on `#FEF2F2`), info (`#1D4ED8` on `#EFF6FF`), inline citation highlight (`#E8F3F5` / active `#CBE7ED` with border `#0F5C6E`)
  - App Shell layout classes trong `index.css`:
    - `.shell` (2-column grid `248px minmax(0, 1fr)` / collapsed `72px minmax(0, 1fr)`, responsive mobile drawer)
    - `.sidebar`, `.sidebar__brand`, `.sidebar__group`, `.sidebar__item`, `.sidebar__item[aria-current="page"]`, `.sidebar__badge`, `.sidebar__footer`
    - `.topbar`, `.breadcrumb`, `.subtabs`, `.subtab-btn`
    - `.studio-grid` (Folia-inspired `360px minmax(0, 1fr)` split layout: left config + progress card, right generous document canvas `.studio-canvas`)
    - `.stage-list`, `.stage-item` (tiến độ tạo bài dạng các bước có icon trạng thái)
    - `.kpi-grid`, `.kpi-card`, `.quick-grid`, `.quick-card` (cho Trang Tổng quan)
    - `.uc-chip` (badge nhỏ kín đáo cho chế độ ánh xạ UC)
  - New SVG icons exported from `Icons.tsx`: `HomeIcon`, `BrandIcon`, `BookIcon`, `PenIcon`, `ClipboardCheckIcon`, `SettingsIcon`, `ChevronLeftIcon`, `ArrowRightIcon`, `MenuIcon`, `SparklesIcon`.

- [ ] **Step 1: Update `app/frontend/index.html`**

Cập nhật `<title>Skyveil Studio — Nội dung GEO có căn cứ</title>`, nạp Google Font `Be Vietnam Pro` (weight 400, 500, 600, 700 — tối ưu tuyệt đối dấu tiếng Việt) và `JetBrains Mono` (weight 400, 500 cho `run_id`, `chunk_id`, số liệu tabular).

- [ ] **Step 2: Update `tokens.css` and `base.css`**

Chuyển `color-scheme: light`, giữ nguyên mọi tên biến `--color-*`, `--space-*`, `--text-*`, `--radius-*` đang được các component cũ dùng để không vỡ style nào, bổ sung `--sidebar-w: 248px`, `--sidebar-w-collapsed: 72px`, `--color-accent-soft`, `--shadow-sm`, `--shadow-card`.

- [ ] **Step 3: Refactor `index.css` for the Sidebar + Topbar + Folia Studio layout**

Giữ nguyên toàn bộ class dùng bởi các panel cũ (`.panel`, `.stat-strip`, `.responsive-table`, `.status-pill--*`, `.alert--*`, `.article-layout`, `.citation-panel`, `.cited`, `.approval-gate`, `.trace-inspector`, `.timeline`, `.empty-state`, `.skeleton-row`) và tinh chỉnh màu sắc sang light mode sạch sẽ, bỏ hiệu ứng `.ticks` khung đen kỹ thuật để thay bằng card trắng có hairline border + shadow cực nhẹ. Thêm style đầy đủ cho `.shell`, `.sidebar`, `.topbar`, `.subtabs`, `.studio-grid`, `.stage-list`, `.kpi-grid`, `.quick-grid`, `.uc-chip` và `@media (max-width: 64rem)` mobile drawer.

- [ ] **Step 4: Add navigation icons to `app/frontend/src/Icons.tsx`**

Cập nhật `BrandMark` (biểu tượng Skyveil hình mái cách nhiệt + trích dẫn tối giản trong khung bo tròn nền `--color-accent`) và export thêm 10 icon điều hướng mới dùng chung chuẩn `base` (`16x16`, `strokeWidth: 1.6`).

- [ ] **Step 5: Verify frontend lint & build**

Run: `cd "app/frontend"; npm run lint; npm run build`
Expected: 0 lint errors, `tsc -b && vite build` succeeds.

- [ ] **Step 6: Commit**

```bash
git add app/frontend/index.html app/frontend/src/tokens.css app/frontend/src/base.css app/frontend/src/index.css app/frontend/src/Icons.tsx
git commit -m "style(frontend): migrate to Light Editorial Enterprise design system and sidebar shell styles"
```

---

### Task 4: API Extensions, Workspace State Provider & Shared Shell Components

**Files:**
- Modify: `app/frontend/src/api.ts`
- Create: `app/frontend/src/state/WorkspaceContext.tsx`
- Create: `app/frontend/src/components/UcBadge.tsx`
- Create: `app/frontend/src/components/AppShell.tsx`
- Create: `app/frontend/src/components/RunProgressRail.tsx`

**Interfaces:**
- Produces in `app/frontend/src/api.ts`:
  - `export type WorkspaceBrandKit = { name: string; tagline?: string; founded?: number; about?: string; mission?: string; service_area?: Record<string, unknown>; products: Array<{ id?: string; name: string; type?: string; attributes?: Record<string, unknown>; price?: string }>; personas: Array<{ id?: string; name: string; profile?: string; concerns?: string[] }>; brand_voice?: { tone?: string; addressing?: Record<string, string>; sentence_length?: string; rules?: string[]; banned_words?: string[] }; competitors: Array<{ name: string; aliases?: string[]; positioning?: string }>; approved_claims?: Array<{ id?: string; claim: string; evidence?: string }>; forbidden_claims?: Array<{ claim: string; reason?: string }> }`
  - `export type WorkspaceConfig = { brand_kit: WorkspaceBrandKit | null; default_brief: string; default_topics: string[]; allowlist: { A: string[]; B: string[]; C: string[] }; governance: { max_ngram_similarity: number; memory_ttl_days: number; pii_blocked: boolean; approval_locks_unverified_numbers: boolean; fact_checker_tools: string[] } }`
  - `export async function fetchWorkspaceConfig(): Promise<WorkspaceConfig>`
- Produces in `app/frontend/src/state/WorkspaceContext.tsx`:
  - `export type WorkflowKey = 'brand' | 'research' | 'studio_write' | 'studio_check' | 'editorial'`
  - `export type RunStatus = 'idle' | 'running' | 'awaiting_approval' | 'done' | 'failed'`
  - `export type WorkflowStreamState = { runId: string | null; status: RunStatus; events: TraceEvent[]; notice: string | null }`
  - `export function WorkspaceProvider({ children }: { children: ReactNode })`
  - `export function useWorkspace()` exposing:
    - `page`, `subTab`, `navigate(page, opts?)`
    - `showUcBadges`, `toggleUcBadges()`
    - `config`, `configError`
    - `runs`, `loadingRuns`, `runsError`, `pendingApprovalCount`, `refreshRuns()`
    - `streams: Record<WorkflowKey, WorkflowStreamState>`
    - `attachWorkflowStream(workflow: WorkflowKey, runId: string, opts?: { reset?: boolean }): void`
    - `startWorkflowRun(workflow: WorkflowKey, starter: () => Promise<string>): Promise<string | null>`
    - `openHistoricalRun(item: RunSummary): void` (chuyển sang đúng trang nghiệp vụ tương ứng và phát lại SSE)
    - Cross-flow handoffs:
      - `activePromptSet: { set: PromptSet; runId: string } | null`, `setActivePromptSet(...)`
      - `researchSeed: { topic: string; questions: string[] } | null`, `sendToResearch(topic, questions)`
      - `sendToStudio(promptSet, runId, topic?)`
      - `memoryVersion: number`, `bumpMemoryVersion()`
- Produces in `app/frontend/src/components/AppShell.tsx`:
  - `export function AppShell({ children }: { children: ReactNode })`: Sidebar thu gọn được (3 nhóm nghiệp vụ, badge đỏ số lượng `pendingApprovalCount` trên `Kế hoạch & Duyệt bài`, nút gạt `Ánh xạ UC` ở chân) + Topbar (nút menu mobile, breadcrumb, trạng thái agent đang chạy nếu bất kỳ workflow nào đang `running` hoặc `awaiting_approval`).
- Produces in `app/frontend/src/components/RunProgressRail.tsx`:
  - `export function RunProgressRail({ workflow, title?, onOpenTrace? }: { workflow: WorkflowKey; title?: string; onOpenTrace?: (runId: string) => void })`: hiển thị card *Tiến độ xử lý* dạng các bước trực quan (kiểu Folia) + `<details>` nhật ký chi tiết SSE + khung lỗi có mã run để tra trace.
- Produces in `app/frontend/src/components/UcBadge.tsx`:
  - `export function UcBadge({ code, k }: { code: string; k?: string })`: trả `null` khi `!showUcBadges`, trả `<span className="uc-chip">` khi bật.

- [ ] **Step 1: Extend `app/frontend/src/api.ts`**

Thêm `WorkspaceBrandKit`, `WorkspaceConfig` và `fetchWorkspaceConfig()` gọi `GET /workspace/config`.

- [ ] **Step 2: Create `app/frontend/src/state/WorkspaceContext.tsx`**

Quản lý đồng thời nhiều `EventSource` theo `WorkflowKey` (lưu `Map<WorkflowKey, () => void>` trong `useRef`, cleanup khi unmount) để chuyển trang giữa chừng không làm đứt luồng SSE. Đồng bộ `page`/`subTab` với `window.location.hash` qua `parseHashRoute`/`formatHashRoute` và lắng nghe sự kiện `hashchange`. Tự động tải `fetchWorkspaceConfig()` và `fetchRuns()` khi khởi động; tự gọi `refreshRuns()` mỗi khi một stream chuyển sang `done`, `failed`, hoặc `awaiting_approval`; tự gọi `bumpMemoryVersion()` khi gặp sự kiện `brand_memory_saved`; tự cập nhật `activePromptSet` khi workflow `brand` xuất ra `output.prompt_set`.

- [ ] **Step 3: Create `UcBadge.tsx`, `AppShell.tsx`, and `RunProgressRail.tsx`**

- `AppShell.tsx`: render BrandMark + `"Skyveil Studio"` + tagline `"Nội dung GEO có căn cứ"`, 3 nhóm sidebar theo `NAV_ITEMS`, nút thu gọn sidebar (`<`), toggle `Hiện ánh xạ UC`, và topbar với breadcrumb + status pill live.
- `RunProgressRail.tsx`: dùng `deriveProgressStages` và `describeEventMeta` từ `src/lib/events.ts` để hiển thị bước tiến độ rõ ràng (không tràn log kỹ thuật trừ khi người dùng mở `<details>Xem nhật ký chi tiết</details>`).

- [ ] **Step 4: Verify TypeScript compilation & lint**

Run: `cd "app/frontend"; npm run lint; npx tsc -b`
Expected: 0 errors.

- [ ] **Step 5: Commit**

```bash
git add app/frontend/src/api.ts app/frontend/src/state/WorkspaceContext.tsx app/frontend/src/components/UcBadge.tsx app/frontend/src/components/AppShell.tsx app/frontend/src/components/RunProgressRail.tsx
git commit -m "feat(frontend): add WorkspaceContext with persistent workflow streams and AppShell"
```

---

### Task 5: Overview Page (`Tổng quan`) & Brand Page (`Thương hiệu`)

**Files:**
- Create: `app/frontend/src/pages/OverviewPage.tsx`
- Create: `app/frontend/src/pages/BrandPage.tsx`
- Modify: `app/frontend/src/Results.tsx` (thêm action callbacks tuỳ chọn trên `PromptTable`)

**Interfaces:**
- Consumes: `useWorkspace()`, `fetchBrandMemories()`, `fetchLatestEval()`, `startRun()`, `ProfileView`, `PromptTable`, `BrandMemoryPanel`, `RunProgressRail`, `TraceInspector`, `UcBadge`.
- Produces:
  - `OverviewPage`:
    - Banner cảnh báo nổi bật nếu `pendingApprovalCount > 0` với nút **"Đi tới Hàng chờ duyệt →"** (`navigate('editorial', { subTab: 'approvals' })`).
    - 4 thẻ KPI: *Bài chờ duyệt*, *Phiên hoạt động*, *Quy tắc thương hiệu đang hiệu lực*, *Chất lượng & Lá chắn an toàn* (đọc từ `GET /evals/latest`, hiển thị pass rate & số kịch bản tấn công bị chặn).
    - 4 thẻ tác vụ nhanh (*Tạo kế hoạch 4 tuần*, *Soạn bài viết mới*, *Nghiên cứu nguồn tin*, *Phân tích brief thương hiệu*).
    - Bảng *Hoạt động gần đây* (5 run mới nhất, bấm để mở lại trực tiếp trong trang nghiệp vụ tương ứng).
  - `BrandPage`:
    - 3 sub-tab:
      1. **Phân tích Brief & Câu hỏi khách hàng** (`brief`, UC-01): form dán brief + 1–3 chủ đề + nút **"Nạp brief mẫu Skyveil"** (điền từ `config.default_brief`), chạy `startWorkflowRun('brand', () => startRun(...))`, cột phải là `RunProgressRail`, dưới là `ProfileView` + `PromptTable` có thanh hành động 1-click **"Nghiên cứu câu hỏi đã chọn →"** và **"Soạn bài với bộ câu hỏi này →"**.
      2. **Quy tắc & Bộ nhớ thương hiệu** (`memory`, UC-09 Memory): render `BrandMemoryPanel` với `refreshKey={memoryVersion}`.
      3. **Hồ sơ chuẩn Skyveil** (`kit`): hiển thị read-only từ `config.brand_kit` (giới thiệu, bảng sản phẩm & giá, chân dung khách hàng, giọng văn & từ cấm, đối thủ hư cấu, khẳng định được phép / bị cấm). Nếu `config.brand_kit === null`, hiện thông báo nhẹ kèm `configError` mà không crash.

- [ ] **Step 1: Add optional handoff props to `PromptTable` in `app/frontend/src/Results.tsx`**

Thêm props tuỳ chọn `onSendToStudio?: () => void` và `onSendToResearch?: (questions: string[]) => void` vào `PromptTable` (mặc định `undefined` để tương thích ngược). Khi truyền vào, hiển thị 2 nút hành động gọn ngay đầu bảng prompt.

- [ ] **Step 2: Create `app/frontend/src/pages/OverviewPage.tsx`**

Gọi `fetchBrandMemories()` và `fetchLatestEval()` song song (bọc `try/catch` độc lập để 1 API lỗi không chặn phần còn lại), kết hợp với `runs` và `pendingApprovalCount` từ `useWorkspace()`.

- [ ] **Step 3: Create `app/frontend/src/pages/BrandPage.tsx`**

Xây dựng thanh `.subtabs` cho 3 tab (`brief` | `memory` | `kit`), đồng bộ với `subTab` từ `useWorkspace()`. Đặt `UcBadge` cạnh tiêu đề từng phân khu (ẩn mặc định). Cho phép mở `TraceInspector` ngay dưới kết quả khi người dùng bấm nút *Xem Trace* trong `RunProgressRail`.

- [ ] **Step 4: Verify lint & TypeScript build**

Run: `cd "app/frontend"; npm run lint; npx tsc -b`
Expected: 0 errors.

- [ ] **Step 5: Commit**

```bash
git add app/frontend/src/Results.tsx app/frontend/src/pages/OverviewPage.tsx app/frontend/src/pages/BrandPage.tsx
git commit -m "feat(frontend): add OverviewPage and BrandPage (brief, memory, brand kit)"
```

---

### Task 6: Research Page (`Nghiên cứu`) & Folia-Style Editorial Studio (`Soạn bài`)

**Files:**
- Create: `app/frontend/src/pages/ResearchPage.tsx`
- Create: `app/frontend/src/pages/StudioPage.tsx`

**Interfaces:**
- Consumes: `useWorkspace()`, `startRunUC02()`, `startRunUC03()`, `startRunUC04()`, `loadPromptSet()`, `ResearchReportView`, `ArticleView`, `FactCheckPanel`, `RunProgressRail`, `TraceInspector`, `UcBadge`.
- Produces:
  - `ResearchPage`:
    - 2 sub-tabs:
      1. **Nghiên cứu chủ đề & Nguồn tin** (`run`, UC-02): form chủ đề + danh sách câu hỏi (tự điền nếu có `researchSeed` từ trang Thương hiệu, kèm nút *"Lấy gợi ý từ bộ câu hỏi thương hiệu"* khi có `activePromptSet`), cột phải `RunProgressRail`, bên dưới là `ResearchReportView` (bảng nguồn đã nạp Tier A/B/C, cờ `suspicious` prompt injection, câu trả lời có trích dẫn).
      2. **Danh sách nguồn tin cậy (Allowlist)** (`sources`): hiển thị các domain từ `config.allowlist` chia 3 nhóm **Tier A (Cơ quan nhà nước / Viện / Tiêu chuẩn)**, **Tier B (Báo chí chính thống / Tài liệu kỹ thuật)**, **Tier C (Blog / Tham khảo)** kèm chú thích quy tắc bằng chứng (số liệu cần ≥ 1 Tier A hoặc ≥ 2 Tier B).
  - `StudioPage` (thiết kế 2 cột kiểu **Folia — Image 3**):
    - Mode switcher ở đỉnh cột trái: **Soạn bài mới (GEO)** (`write`, UC-03) | **Kiểm chứng bản thảo** (`check`, UC-04).
    - Cột trái (`.studio-rail`):
      - Card 1 (*Thông tin bài viết*):
        - Ở chế độ `write`: chọn nguồn Bộ câu hỏi khách hàng từ dropdown các phiên phân tích thương hiệu đã xong (`runs.filter(r => r.uc === 'uc01' && r.status === 'done')`) hoặc dùng `activePromptSet` hiện hành (kèm `<details>` nhập mã run thủ công làm dự phòng); ô nhập chủ đề; danh sách checkbox chọn tối đa 8 prompt; nút chính **"Tạo bản thảo"**.
        - Ở chế độ `check`: nhập tiêu đề + nội dung Markdown cần kiểm chứng; nút chính **"Kiểm chứng sự thật"**.
      - Card 2 (*Tiến độ tạo bài*): `RunProgressRail` cho `studio_write` hoặc `studio_check`.
    - Cột phải (`.studio-canvas` — không gian đọc/duyệt rộng rãi):
      - Khi chưa có bài viết & chưa có báo cáo fact-check: hiển thị Empty State thanh lịch kiểu Folia (*"Chưa có bản thảo — Bản thảo GEO kèm trích dẫn và kết quả kiểm chứng sẽ xuất hiện tại đây"*).
      - Khi có `Article` từ `studio_write` (hoặc `ClaimReport` từ `studio_check`):
        - Thanh công cụ bản thảo gồm tiêu đề bài, số lượng trích dẫn, và nút nổi bật **"Kiểm chứng sự thật bài này"** → gọi trực tiếp `startWorkflowRun('studio_check', () => startRunUC04(generatedArticle))` (truyền nguyên vẹn `Article` gồm `outline`, `markdown`, `citations`) và chuyển tab canvas sang *Kiểm chứng sự thật*!
        - Canvas sub-tabs: **Bản thảo & Trích dẫn** (`ArticleView`) | **Kiểm chứng sự thật** (`FactCheckPanel`) | **Trace & Dòng trích dẫn** (`TraceInspector`).

- [ ] **Step 1: Create `app/frontend/src/pages/ResearchPage.tsx`**

Tổ chức 2 sub-tabs (`run` | `sources`), nhận `researchSeed` từ `WorkspaceContext` qua effect sạch (không ghi đè khi người dùng đã sửa tay), gọi `startRunUC02`, render `ResearchReportView` và bảng Allowlist theo Tier A/B/C.

- [ ] **Step 2: Create `app/frontend/src/pages/StudioPage.tsx`**

Tổ chức bố cục `.studio-grid` kiểu Folia:
- Dropdown chọn bộ câu hỏi tự động lọc các run `uc01` có `status === 'done'` từ `runs` trong `WorkspaceContext` và gọi `loadPromptSet(runId)` khi người dùng chọn (tự động chọn sẵn nếu `activePromptSet` chưa có và danh sách không rỗng).
- Đảm bảo nút **"Kiểm chứng sự thật bài này"** gửi nguyên `Article` vừa tạo tới `startRunUC04(article)` mà không xoá state của `studio_write`.
- Cho phép chuyển qua lại mượt giữa tab canvas *Bản thảo & Trích dẫn*, *Kiểm chứng sự thật*, và *Trace* ngay trong cùng 1 màn hình Tòa soạn.

- [ ] **Step 3: Verify lint & TypeScript build**

Run: `cd "app/frontend"; npm run lint; npx tsc -b`
Expected: 0 errors.

- [ ] **Step 4: Commit**

```bash
git add app/frontend/src/pages/ResearchPage.tsx app/frontend/src/pages/StudioPage.tsx
git commit -m "feat(frontend): add ResearchPage and Folia-style unified StudioPage (Writer + Fact-checker)"
```

---

### Task 7: Editorial Campaign & Approval Center (`Kế hoạch & Duyệt bài`)

**Files:**
- Modify: `app/frontend/src/CalendarView.tsx`
- Create: `app/frontend/src/pages/EditorialPage.tsx`

**Interfaces:**
- Consumes: `useWorkspace()`, `startRunUC09()`, `submitApproval()`, `resumeRun()`, `CalendarView`, `RunProgressRail`, `TraceInspector`, `UcBadge`.
- Produces:
  - `CalendarView.tsx` cập nhật:
    - Tiêu đề nghiệp vụ *"Lịch biên tập 4 tuần (N bài)"* kèm `<UcBadge code="UC-09" k="K4 · K5" />`.
    - Bổ sung checkbox **"Lưu phản hồi biên tập thành quy tắc trong Bộ nhớ thương hiệu"** (`saveToMemory`, mặc định `true`) ngay trong form Approval Gate và truyền `save_to_memory: saveToMemory` vào `onApprove(...)`.
  - `EditorialPage.tsx`:
    - 2 sub-tabs:
      1. **Hàng chờ duyệt** (`approvals`, hiển thị số lượng đang chờ): liệt kê tất cả chiến dịch `uc09` đang ở trạng thái `awaiting_approval` (và các chiến dịch đang dở cần Resume); chọn một chiến dịch tự động gọi `attachWorkflowStream('editorial', runId, { reset: true })` để mở thẳng Cổng phê duyệt (`CalendarView`) kèm bản xem trước bài viết + `FactCheckPanel`.
      2. **Lịch biên tập 4 tuần** (`calendar`): form khởi tạo chiến dịch mới (brief có nút *"Nạp brief mẫu Skyveil"*, 1–3 chủ đề chiến dịch, nút *"Lập kế hoạch & Khởi chạy 8 bài"*), cột phải `RunProgressRail`, bên dưới là `CalendarView` + nút mở `TraceInspector`.

- [ ] **Step 1: Enhance `app/frontend/src/CalendarView.tsx`**

- Thay tiêu đề cứng `Lịch nội dung 4 tuần, UC-09` bằng `Lịch biên tập 4 tuần` + `<UcBadge code="UC-09" k="K4 · K5" />`.
- Thêm state `const [saveToMemory, setSaveToMemory] = useState(true)` và checkbox có nhãn rõ ràng trong `.approval-gate__form`, truyền `save_to_memory: saveToMemory` trong `handleDecision`.
- Chỉnh nhãn trạng thái trong `STATUS_META` gọn gàng hơn (bỏ phần ngoặc tiếng Anh thừa như `(todo)`, `(review)` -> `Chờ làm`, `Đang nghiên cứu`, `Đang soạn thảo`, `Chờ duyệt`, `Đã duyệt`, `Cần xem lại`).

- [ ] **Step 2: Create `app/frontend/src/pages/EditorialPage.tsx`**

- Nếu người dùng vào trang với `subTab === 'approvals'` (hoặc đang có chiến dịch chờ duyệt và chưa chọn chiến dịch nào), hiển thị danh sách chiến dịch chờ duyệt ở đầu và tự mở chiến dịch đầu tiên nếu chỉ có 1 chiến dịch chờ duyệt.
- Khi `onApprove` hoàn tất: gọi `submitApproval(runId, decision)`, `bumpMemoryVersion()`, `refreshRuns()`, rồi `attachWorkflowStream('editorial', runId, { reset: true })`.
- Khi `onResume` chạy: gọi `resumeRun(runId)`, rồi `attachWorkflowStream('editorial', runId, { reset: true })`.

- [ ] **Step 3: Verify lint & TypeScript build**

Run: `cd "app/frontend"; npm run lint; npx tsc -b`
Expected: 0 errors.

- [ ] **Step 4: Commit**

```bash
git add app/frontend/src/CalendarView.tsx app/frontend/src/pages/EditorialPage.tsx
git commit -m "feat(frontend): add EditorialPage approval center and save_to_memory toggle"
```

---

### Task 8: Activity Log, Quality Dashboard, Settings Page & Thin `App.tsx`

**Files:**
- Create: `app/frontend/src/pages/ActivityPage.tsx`
- Create: `app/frontend/src/pages/QualityPage.tsx`
- Create: `app/frontend/src/pages/SettingsPage.tsx`
- Modify: `app/frontend/src/App.tsx`

**Interfaces:**
- Consumes: `useWorkspace()`, `UC_BUSINESS_META`, `AppShell`, `TraceInspector`, `EvalDashboard`, `UcBadge`, tất cả 8 page.
- Produces:
  - `ActivityPage.tsx`:
    - Bộ lọc theo loại nghiệp vụ (`Tất cả`, `Phân tích thương hiệu`, `Nghiên cứu nguồn`, `Soạn bài GEO`, `Kiểm chứng sự thật`, `Chiến dịch 4 tuần`) và trạng thái (`Tất cả`, `Chờ duyệt`, `Đang chạy`, `Hoàn tất`, `Lỗi`).
    - Bảng lịch sử gọn gàng: Mã phiên (`run_id` rút gọn + tooltip đầy đủ), Tác vụ nghiệp vụ (+ `UcBadge` khi bật), Trạng thái tiếng Việt, Thời gian, Hành động: **Mở không gian làm việc** (`openHistoricalRun`), **Xem Trace & Trích dẫn** (`TraceInspector`), **Tiếp tục** (`resumeRun` cho `uc09` chưa xong).
  - `QualityPage.tsx`:
    - Header nghiệp vụ (*Chất lượng nội dung, An toàn & Hồi quy*) kèm `<UcBadge code="Eval · Security" k="K7 · K8" />` và bọc `<EvalDashboard />`.
  - `SettingsPage.tsx`:
    - Hiển thị bảng quy chuẩn vận hành đọc từ `config.governance`: giới hạn trùng lặp 8-gram (`≤ 5%`), thời hạn bộ nhớ thương hiệu (`90 ngày`), chặn PII (`Bật`), khoá duyệt khi còn claim số liệu chưa xác minh (`Bật`), tập công cụ chỉ đọc của Fact-checker (`kb_search`, `web_search`, `fetch_url`), thống kê số lượng tên miền Allowlist theo Tier A/B/C.
    - Card **Chế độ trình diễn / Chấm bài SE373**: công tắc bật/tắt `showUcBadges` kèm bảng đối chiếu nhanh 5 UC chính (`UC-01..UC-09`) ↔ Mục nghiệp vụ tương ứng (mỗi dòng có nút đi thẳng tới mục đó).
  - `App.tsx`: thay toàn bộ 1.220 dòng cũ bằng root component mỏng (~55 dòng) gồm `<WorkspaceProvider>`, `<AppShell>`, và ánh xạ `page` → 1 trong 8 page component.

- [ ] **Step 1: Create `ActivityPage.tsx`, `QualityPage.tsx`, and `SettingsPage.tsx`**

Triển khai đầy đủ 3 trang theo interfaces trên, xử lý đủ trạng thái loading/empty/error.

- [ ] **Step 2: Replace monolithic `app/frontend/src/App.tsx`**

Rút gọn `App.tsx` chỉ còn provider + shell + page router theo `useWorkspace().page`. Đảm bảo không còn import thừa hay biến unused.

- [ ] **Step 3: Verify lint & build**

Run: `cd "app/frontend"; npm run lint; npm run build`
Expected: 0 warnings/errors, production bundle builds cleanly.

- [ ] **Step 4: Commit**

```bash
git add app/frontend/src/pages/ActivityPage.tsx app/frontend/src/pages/QualityPage.tsx app/frontend/src/pages/SettingsPage.tsx app/frontend/src/App.tsx
git commit -m "feat(frontend): add Activity, Quality, Settings pages and switch App.tsx to business workflow shell"
```

---

### Task 9: Copy Polish on Existing Panels & Full Verification Suite

**Files:**
- Modify: `app/frontend/src/BrandMemoryPanel.tsx`
- Modify: `app/frontend/src/FactCheckPanel.tsx`
- Modify: `app/frontend/src/TraceInspector.tsx`
- Modify: `app/frontend/src/EvalDashboard.tsx`
- Modify: `app/frontend/src/ArticleView.tsx`

**Interfaces:**
- Giữ nguyên 100% props và cấu trúc dữ liệu của cả 5 component để không làm vỡ bất kỳ caller nào.

- [ ] **Step 1: Polish enterprise copy in existing panels**

- `BrandMemoryPanel.tsx`: đổi `Bộ nhớ thương hiệu dài hạn (UC-09)` → `Quy tắc & Bộ nhớ thương hiệu` + `<UcBadge code="UC-09" k="K4" />`; đổi `Quy định lưu giữ (K4 & D-24)` → `Chính sách lưu giữ & bảo mật dữ liệu`; đổi `Cổng duyệt bài UC-09` → `Hàng chờ duyệt bài`.
- `FactCheckPanel.tsx`: giữ nguyên `Read-only Verifier`, `Tools: kb_search, web_search, fetch_url` và timeline `Writer ↔ Fact-checker`; bỏ chuỗi cứng `(UC-03)` / `(UC-04)` trong `formatAgentLabel` (đổi thành `Biên tập viên AI (Writer)` và `Kiểm định viên độc lập (Fact-checker)`), gắn `<UcBadge code="UC-04" k="K3 · K6 · K7" />` ở header.
- `TraceInspector.tsx`: đổi mô tả empty state của citation lineage sang ngôn ngữ nghiệp vụ (*"Phiên chạy này chưa phát sinh trích dẫn nguồn"*), gắn nhãn nghiệp vụ cho `data.uc` song song với badge kỹ thuật trong trình xem kỹ thuật.
- `EvalDashboard.tsx`: giữ nguyên bảng số liệu theo UC & Security (vì đây là bảng kiểm thử kỹ thuật), tinh chỉnh heading nhẹ cho khớp Light Editorial theme.
- `ArticleView.tsx`: rà soát lại contrast màu highlight câu trích dẫn `.cited` trên nền giấy sáng `#FAF9F6` / `#FFFFFF`.

- [ ] **Step 2: Run full automated verification suite**

Run:
1. `ruff check .`
2. `pytest`
3. `node --test app/frontend/src/lib/navigation.test.ts`
4. `cd "app/frontend"; npm run lint; npm run build`

Expected: Toàn bộ lệnh đều exit code 0, không có lỗi lint, type, hoặc test nào fail.

- [ ] **Step 3: Manual UI smoke verification checklist (khi chạy local)**

Chạy backend `uvicorn app.backend.main:app` + frontend `npm run dev` trong `app/frontend` và kiểm chứng 6 luồng thực tế trên trình duyệt (desktop 1440px & mobile 390px):
1. Sidebar hiển thị 3 nhóm nghiệp vụ sạch sẽ, không hiện mã `UC-01..UC-09` mặc định; bật công tắc `Ánh xạ UC` ở chân sidebar → badge `UC-01..UC-09` hiện tức thì và giữ nguyên sau F5.
2. `Thương hiệu` → nạp brief mẫu Skyveil, chạy phân tích → bấm 1-click **"Soạn bài với bộ câu hỏi này →"** → chuyển sang `Soạn bài` với PromptSet đã nạp sẵn.
3. `Soạn bài` → tạo bài viết → bấm **"Kiểm chứng sự thật bài này"** → chạy Fact-check trực tiếp trên bài vừa sinh và xem kết quả ngay trong tab *Kiểm chứng sự thật*.
4. `Kế hoạch & Duyệt bài` → khởi chạy chiến dịch 4 tuần → khi dừng ở Approval Gate, badge đỏ hiện trên sidebar; kiểm tra nút Duyệt bị khoá nếu có claim chặn; thử Reject kèm bật `save_to_memory` → kiểm tra quy tắc mới hiện trong `Thương hiệu → Quy tắc & Bộ nhớ`.
5. `Nhật ký hoạt động` → lọc, bấm **Mở không gian làm việc** mở đúng trang nghiệp vụ, bấm **Xem Trace** thấy đầy đủ thống kê token/USD và bảng tra ngược trích dẫn.
6. `Chất lượng & An toàn` & `Cấu hình & Quy chuẩn` → hiển thị đúng report eval, 7 case tấn công, regression và danh sách Allowlist Tier A/B/C.

- [ ] **Step 4: Final Commit**

```bash
git add app/frontend/src/BrandMemoryPanel.tsx app/frontend/src/FactCheckPanel.tsx app/frontend/src/TraceInspector.tsx app/frontend/src/EvalDashboard.tsx app/frontend/src/ArticleView.tsx
git commit -m "polish(frontend): align panel copy and light-mode contrast with Skyveil Studio"
```
