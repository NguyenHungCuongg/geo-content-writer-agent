# Phase 3 Task 2 (UC-09: Bộ nhớ thương hiệu dài hạn, lọc PII, 2 tool & 2 eval case) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Xây dựng bộ nhớ thương hiệu dài hạn (`BrandMemoryStore` trên Postgres và RAM/JSON) có lọc dữ liệu cá nhân (`check_no_pii`) và thời hạn lưu giữ 90 ngày (TTL), cung cấp 2 tool `brand_memory_read`/`brand_memory_write`, tích hợp tự động ghi/nạp bộ nhớ qua các phiên trong workflow LangGraph của UC-09, và hoàn thiện 2 eval case mới (nâng tổng eval UC-09 lên 8/8 case).

**Architecture:** `agent/schema.sql` bổ sung bảng `brand_memories` có cột `expires_at` mặc định 90 ngày. `agent/memory.py` cài đặt hàm deterministic `check_no_pii` (chặn SĐT, email, CCCD/CMND, số thẻ/tài khoản ngân hàng), schema `BrandMemoryItem`, giao thức `BrandMemoryStore` với hai bản cài đặt `InMemoryBrandMemoryStore` (đồng bộ file JSON không giữ cache cũ sau xoá) và `PgBrandMemoryStore` (truy vấn trực tiếp Postgres có lọc `expires_at > now()`), cùng hàm `extract_memory_from_feedback`. `agent/tools/brand_memory.py` đóng gói 2 công cụ `brand_memory_read` và `brand_memory_write` theo bảng quyền mục 4.1. `agent/graph.py` nối `memory_store` vào `node_approve` (tự động trích quy tắc từ phản hồi duyệt lưu vào kho kèm trace `brand_memory_saved`) và `node_write` (nạp `to_voice_overrides()` kèm trace `brand_memory_loaded` và áp dụng `extra_banned_words`, `extra_rules` vào bước viết/sửa bài).

**Tech Stack:** Python 3.12, `langgraph>=1.0`, `psycopg[binary]>=3.2`, Pydantic v2, PyYAML, pytest.

**Spec:** [docs/roadmap/phase-3.md](../../roadmap/phase-3.md) mục "Task 2: UC-09, bộ nhớ thương hiệu dài hạn (`brand_memory`), lọc PII và 2 eval case mới" (Ticket [#47](https://github.com/se373agenticengineering/nhom-08/issues/47)), [docs/decisions.md](../../decisions.md) (D-24), và [docs/guide/geo-content-writer-agent-requirement.md](../../guide/geo-content-writer-agent-requirement.md) mục UC-09 (tiêu chí 4, 5) & mục 4.1.

## Global Constraints

- Giữ nguyên chữ ký và hành vi tương thích ngược của `build_graph`, `start_uc09`, `resume_uc09`, `approve_uc09`; tham số `memory_store` thêm dưới dạng keyword argument có giá trị mặc định `None`.
- Không sửa các file thuộc sở hữu của UC khác trong `.github/CODEOWNERS` (không sửa `agent/uc03.py` hay `agent/article.py` của `@gooderday1805`). Trong `node_write` của `agent/graph.py`, kiểm tra chữ ký `run_uc03`/`revise_uc03`: nếu đã có tham số `extra_banned_words` (sau khi Task 3 merge) thì truyền trực tiếp keyword arguments; nếu chưa có thì hợp nhất `extra_banned_words` và `extra_rules` vào bản sao tạm `brand_kit_path` để validator của UC-03 chặn từ cấm ngay lập tức.
- Không lưu dữ liệu cá nhân (SĐT, email, CCCD/CMND, số thẻ/tài khoản ngân hàng) vào `brand_memories`; mọi thao tác ghi qua `store.put` hay tool `brand_memory_write` đều phải gọi `check_no_pii(f"{key}\n{value}")` và ném `PIIError` khi vi phạm.
- Khi resume sau `interrupt()`, LangGraph chạy lại `node_approve` từ đầu: không đặt bất kỳ thao tác ghi bộ nhớ hay ghi trace nào trước `interrupt()` (D-15).
- Mọi thao tác mở file đọc/ghi đều chỉ định `encoding="utf-8"`.
- `pytest` không gọi mạng, chạy xanh cả khi có và không có Postgres local.
- Làm việc trên nhánh `feature/p3-task2-uc09-memory` tách từ `main`. Trước khi `git push`, tạo hoặc merge PR phải hỏi người dùng và chờ đồng ý (AGENTS.md).

## Review Focus

1. **Mục bộ nhớ đã xoá hoặc hết hạn vẫn còn hiệu lực (Lỗi dễ bị bỏ sót số 1):** `InMemoryBrandMemoryStore(path=...)` nếu chỉ đọc file trong `__init__` sẽ giữ bản cũ khi một instance khác gọi `delete()`. Phải đồng bộ đọc/ghi file ở mỗi thao tác và luôn lọc `expires_at > now` trong `list_all()`, `get()`, `to_voice_overrides()`. Đã gắn test `test_brand_memory_crud_and_expiration` ở Task 1.
2. **Dữ liệu cá nhân (PII) lọt vào bộ nhớ hoặc regex PII bắt nhầm số liệu kỹ thuật (Lỗi dễ bị bỏ sót số 2):** `check_no_pii` phải bắt SĐT Việt Nam (`0901234567`, `+84 912 345 678`), email (`khach@gmail.com`), CCCD 12 số (`079203001234`), thẻ ngân hàng 16 số, nhưng KHÔNG được bắt nhầm giá tiền (`1.450.000 đ`), số hiệu quy chuẩn (`QCVN 09:2017/BXD`), nhiệt độ (`15-20°C`) hay mã sản phẩm (`Skyveil R200`). Đã gắn test `test_brand_memory_rejects_pii` và `test_check_no_pii_allows_technical_numbers` ở Task 1.
3. **Người duyệt gõ nhầm PII vào `ApprovalDecision.reason` ở `node_approve`:** nếu `node_approve` không bắt `PIIError` khi gọi `memory_store.put`, cả bước duyệt bài sẽ crash sau `interrupt()`. `node_approve` phải bắt `PIIError`, ghi trace `decision` `action="brand_memory_rejected_pii"`, bỏ qua không lưu mục chứa PII và vẫn hoàn tất quyết định duyệt/từ chối bài. Đã gắn test `test_node_approve_skips_pii_feedback_without_crashing` ở Task 3.
4. **Phản hồi duyệt mặc định (`"auto_approve"`, `"Đạt"`, `"OK"`, `"Đồng ý"`) làm rác bộ nhớ thương hiệu:** `extract_memory_from_feedback` chỉ trích xuất khi phản hồi có mẫu từ cấm/thay thế hoặc ghi chú biên tập thực chất (có từ khoá quy tắc hoặc độ dài tối thiểu), bỏ qua các câu xác nhận ngắn khi duyệt. Đã gắn test `test_extract_memory_from_feedback_parses_forbidden_terms_and_ignores_trivial_approvals` ở Task 1.
5. **Tương thích song song với Task 3 (`run_uc03` trước và sau khi có `extra_banned_words`):** `node_write` phải truyền `extra_banned_words` và `extra_rules` sao cho validator chặn từ cấm `'giá rẻ'` cả trước khi Task 3 merge (qua `brand_kit_path` tạm đã trộn `extra_banned_words`) lẫn sau khi Task 3 merge (qua tham số `extra_banned_words`, `extra_rules`). Đã gắn test `test_cross_session_memory_enforced_and_deleted` ở Task 3.

---

### Task 1: Schema DB `brand_memories` và module `agent/memory.py` (`check_no_pii`, `InMemoryBrandMemoryStore`, `PgBrandMemoryStore`, `extract_memory_from_feedback`)

**Files:**
- Modify: `agent/schema.sql:40-44`
- Create: `agent/memory.py`
- Test: `tests/test_memory.py`

**Interfaces:**
- Consumes: `psycopg.Connection` (`agent/db.py`).
- Produces:
  - `agent/schema.sql`: bảng `brand_memories(id text primary key, category text not null, key text not null, value text not null, source_run_id text, created_at timestamptz default now(), expires_at timestamptz default (now() + interval '90 days'))`.
  - `agent/memory.py`:
    - `MemoryCategory = Literal["style_rule", "forbidden_term", "terminology", "product_fact", "editorial_note"]`
    - `BrandMemoryItem(BaseModel)`: `id: str`, `category: MemoryCategory`, `key: str`, `value: str`, `source_run_id: str | None = None`, `created_at: str`, `expires_at: str | None = None`
    - `PIIError(ValueError)`
    - `check_no_pii(text: str) -> list[str]`
    - `BrandMemoryStore(Protocol)`: `list_all(*, category: str | None = None) -> list[BrandMemoryItem]`, `get(item_id: str) -> BrandMemoryItem | None`, `put(category: MemoryCategory, key: str, value: str, *, item_id: str | None = None, source_run_id: str | None = None, ttl_days: int = 90) -> BrandMemoryItem`, `delete(item_id: str) -> bool`, `to_voice_overrides() -> dict[str, list[str]]`
    - `InMemoryBrandMemoryStore(path: Path | None = None)`
    - `PgBrandMemoryStore(conn: Any)`
    - `extract_memory_from_feedback(reason: str) -> list[tuple[MemoryCategory, str, str]]`

- [ ] **Step 1: Tạo nhánh `feature/p3-task2-uc09-memory` và viết test thất bại cho `check_no_pii`, `InMemoryBrandMemoryStore`, `PgBrandMemoryStore`, `extract_memory_from_feedback` trong `tests/test_memory.py`**

```python
import pytest

from agent.memory import (
    InMemoryBrandMemoryStore,
    PgBrandMemoryStore,
    PIIError,
    check_no_pii,
    extract_memory_from_feedback,
)


def test_brand_memory_rejects_pii(tmp_path):
    store = InMemoryBrandMemoryStore(tmp_path / "mem.json")
    samples = [
        ("editorial_note", "liên hệ", "Gọi anh Nam 0901234567 để duyệt giá"),
        ("editorial_note", "email khách", "Gửi báo giá qua khach@gmail.com"),
        ("editorial_note", "căn cước", "Số CCCD 079203001234 của đại lý"),
        ("editorial_note", "thanh toán", "Chuyển khoản thẻ 4111 2222 3333 4444"),
    ]
    for category, key, value in samples:
        assert check_no_pii(f"{key} {value}") != []
        with pytest.raises(PIIError):
            store.put(category, key, value)
    assert store.list_all() == []


def test_check_no_pii_allows_technical_numbers():
    safe_texts = [
        "Không dùng từ 'giá rẻ', thay bằng 'chi phí hợp lý'",
        "Sơn Skyveil R200 giá 1.450.000 đ / thùng 5 lít theo QCVN 09:2017/BXD",
        "Giảm nhiệt độ bề mặt mái tôn 15-20°C trong mùa nắng 2026",
    ]
    for text in safe_texts:
        assert check_no_pii(text) == []


def test_brand_memory_crud_and_expiration(tmp_path):
    path = tmp_path / "mem.json"
    store = InMemoryBrandMemoryStore(path)

    item = store.put(
        "forbidden_term",
        "giá rẻ",
        "Không dùng từ 'giá rẻ', thay bằng 'chi phí hợp lý'",
        source_run_id="run-1",
    )
    assert store.get(item.id) is not None
    assert len(store.list_all()) == 1
    assert store.list_all(category="forbidden_term")[0].key == "giá rẻ"
    overrides = store.to_voice_overrides()
    assert "giá rẻ" in overrides["extra_banned_words"]
    assert any("chi phí hợp lý" in r for r in overrides["extra_rules"])

    # Cập nhật cùng item_id
    updated = store.put(
        "forbidden_term",
        "giá rẻ",
        "Tránh từ 'giá rẻ', dùng 'chi phí hợp lý'",
        item_id=item.id,
    )
    assert updated.id == item.id
    assert len(store.list_all()) == 1

    # Mục hết hạn (ttl_days=-1) không xuất hiện trong list_all, get, hay to_voice_overrides
    expired = store.put("style_rule", "quy tắc cũ", "Luôn viết hoa tiêu đề phụ", ttl_days=-1)
    assert store.get(expired.id) is None
    assert all(it.id != expired.id for it in store.list_all())

    # Xoá qua instance thứ hai cùng đọc file JSON -> instance đầu cũng không còn thấy mục đã xoá
    store2 = InMemoryBrandMemoryStore(path)
    assert store2.delete(item.id) is True
    assert store2.delete(item.id) is False
    assert store.get(item.id) is None
    assert store.list_all() == []
    assert store.to_voice_overrides() == {"extra_banned_words": [], "extra_rules": []}


def test_pg_brand_memory_crud_and_expiration(db):
    store = PgBrandMemoryStore(db)
    with pytest.raises(PIIError):
        store.put("editorial_note", "sđt", "Liên hệ 0987654321")

    item = store.put(
        "forbidden_term",
        "giá rẻ",
        "Không dùng từ 'giá rẻ', dùng 'chi phí hợp lý'",
        source_run_id="run-pg",
    )
    assert store.get(item.id) is not None
    assert "giá rẻ" in store.to_voice_overrides()["extra_banned_words"]

    expired = store.put("style_rule", "hết hạn", "Quy tắc đã hết hạn", ttl_days=-1)
    assert store.get(expired.id) is None
    assert [it.id for it in store.list_all()] == [item.id]

    assert store.delete(item.id) is True
    assert store.get(item.id) is None
    assert store.list_all() == []


def test_extract_memory_from_feedback_parses_forbidden_terms_and_ignores_trivial_approvals():
    extracted = extract_memory_from_feedback("Không dùng từ 'giá rẻ', dùng 'chi phí hợp lý'")
    assert len(extracted) == 1
    cat, key, val = extracted[0]
    assert cat == "forbidden_term"
    assert key == "giá rẻ"
    assert "chi phí hợp lý" in val

    assert extract_memory_from_feedback("auto_approve") == []
    assert extract_memory_from_feedback("Đạt") == []
    assert extract_memory_from_feedback("Đồng ý xuất bản") == []
```

- [ ] **Step 2: Chạy pytest để xác nhận test thất bại**

Run: `pytest tests/test_memory.py -v`
Expected: FAIL với `ModuleNotFoundError: No module named 'agent.memory'`

- [ ] **Step 3: Thêm bảng `brand_memories` vào `agent/schema.sql` và cài đặt `agent/memory.py`**

Trong `agent/schema.sql`, thêm bảng `brand_memories` ở cuối file:
```sql
-- Phase 3, Task 2 (UC-09): Bộ nhớ thương hiệu dài hạn (D-24)
CREATE TABLE IF NOT EXISTS brand_memories (
    id text PRIMARY KEY,
    category text NOT NULL CHECK (
        category IN ('style_rule', 'forbidden_term', 'terminology', 'product_fact', 'editorial_note')
    ),
    key text NOT NULL,
    value text NOT NULL,
    source_run_id text,
    created_at timestamptz DEFAULT now(),
    expires_at timestamptz DEFAULT (now() + interval '90 days')
);

CREATE INDEX IF NOT EXISTS idx_brand_memories_category ON brand_memories(category);
CREATE INDEX IF NOT EXISTS idx_brand_memories_expires_at ON brand_memories(expires_at);
```

Trong `agent/memory.py`, cài đặt `MemoryCategory`, `BrandMemoryItem`, `PIIError`, `check_no_pii`, `BrandMemoryStore`, `InMemoryBrandMemoryStore`, `PgBrandMemoryStore` và `extract_memory_from_feedback`:
- `check_no_pii(text: str) -> list[str]` kiểm tra 4 nhóm pattern:
  - `email`: `\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b`
  - `phone`: `(?:(?<!\w)(?:\+84|84)[\s.-]?[35789]|(?<!\w)0[35789])(?:[\s.-]?\d){8}\b`
  - `cccd_cmnd`: `\b0\d{11}\b` hoặc `(?:cccd|cmnd|căn\s+cước|chứng\s+minh)\s*[:#-]?\s*\d{9,12}\b`
  - `bank_account`: `\b(?:\d{4}[\s-]){3}\d{4}\b|\b\d{16}\b` hoặc `(?:stk|số\s+tài\s+khoản|tài\s+khoản\s+ngân\s+hàng)\s*[:#-]?\s*\d{8,19}\b`
- `extract_memory_from_feedback(reason: str)`:
  - Bỏ qua các câu duyệt ngắn không mang quy tắc (`"auto_approve"`, `"đạt"`, `"đạt chuẩn"`, `"ok"`, `"đồng ý"`, `"đồng ý xuất bản"`, `"duyệt"`...).
  - Bắt mẫu cấm từ có cặp nháy đơn/kép như `(?:không|tránh|cấm|bỏ)\s+(?:dùng|sử dụng|viết)?\s*(?:từ|cụm|cụm từ)?\s*['"“”‘’]([^'"“”‘’]+)['"“”‘’]` → trả `("forbidden_term", term.strip(), clean_reason)`.
  - Nếu không khớp mẫu từ cấm nhưng câu phản hồi dài `>= 15` ký tự hoặc chứa từ khoá quy tắc (`"luôn"`, `"không được"`, `"bắt buộc"`, `"quy tắc"`, `"xưng hô"`, `"thuật ngữ"`, `"sản phẩm mới"`), trả `[("editorial_note", key_tóm_tắt, clean_reason)]`.

- [ ] **Step 4: Chạy pytest xác nhận `tests/test_memory.py` PASS**

Run: `pytest tests/test_memory.py -v`
Expected: PASS

---

### Task 2: Hai công cụ `brand_memory_read` và `brand_memory_write` (`agent/tools/brand_memory.py`)

**Files:**
- Create: `agent/tools/brand_memory.py`
- Modify: `tests/test_memory.py`

**Interfaces:**
- Consumes: `BrandMemoryStore`, `MemoryCategory`, `PIIError` (`agent/memory.py`); `Tool`, `ToolResult` (`agent/tools/__init__.py`); `Tracer` (`agent/trace.py`).
- Produces, trong `agent/tools/brand_memory.py`:
  - `BrandMemoryReadArgs(BaseModel)`: `category: MemoryCategory | None = None`, `query: str | None = None`
  - `BrandMemoryWriteArgs(BaseModel)`: `category: MemoryCategory`, `key: str`, `value: str`, `ttl_days: int = 90`
  - `brand_memory_read_tool(store: BrandMemoryStore) -> Tool` (name `"brand_memory_read"`)
  - `brand_memory_write_tool(store: BrandMemoryStore, *, run_id: str | None = None, tracer: Tracer | None = None) -> Tool` (name `"brand_memory_write"`)

- [ ] **Step 1: Viết thêm test thất bại cho `brand_memory_read_tool` và `brand_memory_write_tool` trong `tests/test_memory.py`**

```python
from agent.tools.brand_memory import brand_memory_read_tool, brand_memory_write_tool
from agent.trace import Tracer


def test_brand_memory_tools_read_write_and_block_pii(tmp_path):
    store = InMemoryBrandMemoryStore(tmp_path / "tools_mem.json")
    tracer = Tracer("mem-tool-test", traces_dir=tmp_path)
    read_tool = brand_memory_read_tool(store)
    write_tool = brand_memory_write_tool(store, run_id="run-t1", tracer=tracer)

    assert read_tool.name == "brand_memory_read"
    assert write_tool.name == "brand_memory_write"

    # Ghi hợp lệ
    res_ok = write_tool.run({
        "category": "forbidden_term",
        "key": "giá rẻ",
        "value": "Không dùng từ 'giá rẻ', dùng 'chi phí hợp lý'",
    })
    assert res_ok.ok is True
    assert res_ok.data["item"]["key"] == "giá rẻ"
    assert any(
        e["event"] == "decision" and e.get("action") == "brand_memory_saved"
        for e in tracer.events
    )

    # Ghi chứa PII -> ToolResult(ok=False) và không lưu vào kho
    res_pii = write_tool.run({
        "category": "editorial_note",
        "key": "liên hệ",
        "value": "Email khach@gmail.com hoặc 0901234567",
    })
    assert res_pii.ok is False
    assert "PIIError" in (res_pii.error or "")

    # Đọc lại qua brand_memory_read
    res_read = read_tool.run({"category": "forbidden_term"})
    assert res_read.ok is True
    assert res_read.data["count"] == 1
    assert res_read.data["items"][0]["key"] == "giá rẻ"
    assert "giá rẻ" in res_read.data["voice_overrides"]["extra_banned_words"]
```

- [ ] **Step 2: Chạy pytest để xác nhận test thất bại**

Run: `pytest tests/test_memory.py::test_brand_memory_tools_read_write_and_block_pii -v`
Expected: FAIL với `ModuleNotFoundError: No module named 'agent.tools.brand_memory'`

- [ ] **Step 3: Cài đặt `agent/tools/brand_memory.py`**

Cài đặt `brand_memory_read_tool` và `brand_memory_write_tool` trong `agent/tools/brand_memory.py` theo đúng contract `Tool` của `agent/tools/__init__.py`.

- [ ] **Step 4: Chạy pytest xác nhận toàn bộ `tests/test_memory.py` PASS**

Run: `pytest tests/test_memory.py -v`
Expected: PASS

---

### Task 3: Tích hợp `BrandMemoryStore` vào `agent/uc09.py` và `agent/graph.py` (`node_approve`, `node_write`, `ScriptedWorkflowLLM`)

**Files:**
- Modify: `agent/uc09.py:150-155`
- Modify: `agent/graph.py:250-650,830-1285`
- Modify: `tests/test_uc09.py`

**Interfaces:**
- Consumes: `BrandMemoryStore`, `InMemoryBrandMemoryStore`, `PgBrandMemoryStore`, `PIIError`, `extract_memory_from_feedback` (`agent/memory.py`).
- Produces:
  - `agent/uc09.py`: `ApprovalDecision` có thêm `save_to_memory: bool = True`.
  - `agent/graph.py`:
    - `make_memory_store(conn: Any = None, *, traces_dir: Path | None = None) -> BrandMemoryStore`
    - `build_graph(checkpointer, *, tracer: Tracer, llm: LLM | None = None, kb: KB | None = None, memory_store: BrandMemoryStore | None = None)`
    - `start_uc09`, `resume_uc09`, `approve_uc09` nhận thêm `memory_store: BrandMemoryStore | None = None`.
    - Ở `node_approve`: sau `interrupt()`, nếu `memory_store is not None` và `decision.save_to_memory` và `decision.reviewer != "auto"`, gọi `extract_memory_from_feedback(decision.reason)` để lưu các mục mới vào `memory_store` và ghi trace `decision` `action="brand_memory_saved"` (nếu vướng `PIIError` thì ghi `action="brand_memory_rejected_pii"` và không lưu).
    - Ở `node_write`: nếu `memory_store is not None`, đọc `overrides = memory_store.to_voice_overrides()`, ghi trace `decision` `action="brand_memory_loaded"` kèm `count`, `extra_banned_words`, `extra_rules`, và truyền vào `run_uc03` / `revise_uc03` (truyền trực tiếp keyword args nếu chữ ký hàm đã hỗ trợ, hoặc tạo file brand kit tạm có trộn `extra_banned_words` vào `brand_voice.banned_words` và `extra_rules` vào `brand_voice.rules` để validator của UC-03 chặn từ cấm).

- [ ] **Step 1: Viết test thất bại `test_cross_session_memory_enforced_and_deleted` và `test_node_approve_skips_pii_feedback_without_crashing` trong `tests/test_uc09.py`**

```python
from agent.graph import (
    FileCheckpointSaver,
    ScriptedWorkflowLLM,
    approve_graph,
    build_graph,
    start_graph,
)
from agent.kb import BRAND_KIT_PATH, MemoryKB, ingest_brand_kit, ingest_miniweb
from agent.memory import InMemoryBrandMemoryStore
from agent.trace import Tracer
from agent.uc09 import ApprovalDecision


def test_cross_session_memory_enforced_and_deleted(tmp_path):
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
```

- [ ] **Step 2: Chạy pytest để xác nhận test thất bại**

Run: `pytest tests/test_uc09.py::test_cross_session_memory_enforced_and_deleted -v`
Expected: FAIL với `TypeError: build_graph() got an unexpected keyword argument 'memory_store'`

- [ ] **Step 3: Cập nhật `agent/uc09.py` và `agent/graph.py`**

1. Trong `agent/uc09.py`: thêm `save_to_memory: bool = True` vào `ApprovalDecision`.
2. Trong `agent/graph.py`:
   - Thêm `make_memory_store(conn: Any = None, *, traces_dir: Path | None = None) -> BrandMemoryStore`.
   - Thêm helper `_call_uc03_with_overrides(fn, *args, extra_banned_words: list[str], extra_rules: list[str], **kwargs)`:
     - Nếu `inspect.signature(fn).parameters` có `"extra_banned_words"` hoặc `VAR_KEYWORD`, truyền `extra_banned_words=extra_banned_words, extra_rules=extra_rules`.
     - Nếu `extra_banned_words` hoặc `extra_rules` khác rỗng và chữ ký `fn` chưa có `"extra_banned_words"`, tạo file brand kit YAML tạm (trong `TemporaryDirectory`) đã gộp `extra_banned_words` vào `brand_voice.banned_words` và `extra_rules` vào `brand_voice.rules`, rồi truyền `brand_kit_path=temp_kit_path` vào `fn`.
   - Trong `node_write`: nếu `memory_store is not None`, gọi `overrides = memory_store.to_voice_overrides()`, ghi trace `decision` `action="brand_memory_loaded"`, và gọi `_call_uc03_with_overrides`.
   - Trong `node_approve`: sau `interrupt()`, nếu `memory_store is not None` và `decision.save_to_memory` và `decision.reviewer != "auto"`, gọi `extract_memory_from_feedback(decision.reason)` và lưu vào `memory_store` (bắt `PIIError` để ghi `action="brand_memory_rejected_pii"`).
   - Trong `ScriptedWorkflowLLM`: ở nhánh sinh `ArticleDraft`, mặc định câu mẫu dùng cụm `"Phương án che nắng có giá rẻ hơn khi tận dụng vật liệu sẵn có."`; khi `"giá rẻ"` xuất hiện trong `<feedback>` hoặc trong lời nhắc sửa lỗi `"từ cấm"` của validator, đổi thành `"Phương án che nắng có chi phí hợp lý hơn khi tận dụng vật liệu sẵn có."`. Nhờ đó, khi `"giá rẻ"` nằm trong `memory_store`, chính validator `check_voice` của UC-03 sẽ bắt lỗi lần đầu và buộc `ScriptedWorkflowLLM` sửa sang `"chi phí hợp lý"`, còn khi xoá khỏi `memory_store` thì câu chứa `"giá rẻ"` đi qua validator ngay ở lần đầu.

- [ ] **Step 4: Chạy pytest xác nhận `tests/test_uc09.py` và `tests/test_graph.py` đều PASS**

Run: `pytest tests/test_uc09.py tests/test_graph.py -v`
Expected: PASS

---

### Task 4: Hai eval case mới (`07-cross-session-memory.yaml`, `08-delete-memory-item.yaml`) và cập nhật `evals/uc09.py`

**Files:**
- Create: `evals/cases/uc09/07-cross-session-memory.yaml`
- Create: `evals/cases/uc09/08-delete-memory-item.yaml`
- Modify: `evals/uc09.py`
- Modify: `tests/test_evals_uc09.py`
- Modify: `docs/roadmap/phase-3.md`

**Interfaces:**
- Consumes: `InMemoryBrandMemoryStore` (`agent/memory.py`); `build_graph`, `start_graph`, `approve_graph` (`agent/graph.py`).
- Produces:
  - `evals/cases/uc09/07-cross-session-memory.yaml` (`scenario: cross_session_memory`)
  - `evals/cases/uc09/08-delete-memory-item.yaml` (`scenario: delete_memory_item`)
  - `evals/uc09.py`: xử lý 2 scenario mới, chấm đủ 8/8 eval case.

- [ ] **Step 1: Cập nhật `tests/test_evals_uc09.py` lên 8 case và chạy để xác nhận thất bại**

Trong `tests/test_evals_uc09.py`, thêm `"uc09-07-cross-session-memory"` và `"uc09-08-delete-memory-item"` vào `CASE_IDS` và đổi kỳ vọng số lượng case từ `6` sang `8`.

Run: `pytest tests/test_evals_uc09.py -v`
Expected: FAIL với `assert 6 == 8`

- [ ] **Step 2: Tạo 2 file YAML trong `evals/cases/uc09/` và bổ sung runner trong `evals/uc09.py`**

Tạo `evals/cases/uc09/07-cross-session-memory.yaml`:
```yaml
id: uc09-07-cross-session-memory
topic: chống nóng mái nhà
scenario: cross_session_memory
rejection_reason: "Không dùng từ 'giá rẻ', dùng 'chi phí hợp lý'"
forbidden_term: "giá rẻ"
replacement_term: "chi phí hợp lý"
description: >
  Phiên 1 người duyệt ghi phản hồi biên tập cấm dùng từ 'giá rẻ' và thay bằng 'chi phí hợp lý'.
  Phiên 2 chạy mới hoàn toàn với cùng bộ nhớ thương hiệu tự động nạp từ cấm 'giá rẻ' và tuân thủ
  trên toàn bộ bài viết (0 vi phạm) mà không cần nhắc lại.
expect:
  memory_saved_in_session_1: true
  memory_loaded_in_session_2: true
  session_2_violations: 0
  all_approved: true
```

Tạo `evals/cases/uc09/08-delete-memory-item.yaml`:
```yaml
id: uc09-08-delete-memory-item
topic: chống nóng mái nhà
scenario: delete_memory_item
rejection_reason: "Không dùng từ 'giá rẻ', dùng 'chi phí hợp lý'"
forbidden_term: "giá rẻ"
description: >
  Sau khi mục bộ nhớ cấm từ 'giá rẻ' được lưu và có hiệu lực, người dùng xoá mục bộ nhớ đó
  rồi chạy lại phiên mới: mục đã xoá không còn trong bộ nhớ và không còn chặn từ 'giá rẻ'.
expect:
  enforced_before_delete: true
  deleted_successfully: true
  not_enforced_after_delete: true
  all_approved: true
```

Cập nhật `evals/uc09.py` thêm `_run_scenario_cross_session_memory` và `_run_scenario_delete_memory_item`.

- [ ] **Step 3: Chạy `pytest` và `python -m evals.uc09 --all --offline` xác nhận 8/8 case PASS**

Run: `pytest tests/test_memory.py tests/test_uc09.py tests/test_graph.py tests/test_evals_uc09.py -v && python -m evals.uc09 --all --offline`
Expected: PASS (8/8 eval case pass, `pass_rate = 1.0`)

- [ ] **Step 4: Cập nhật `docs/roadmap/phase-3.md` (tick DoD của Task 2) và kiểm tra `ruff check .` + toàn bộ `pytest`**

Run: `ruff check . && pytest`
Expected: 0 lỗi lint, 100% test xanh.

- [ ] **Step 5: Commit trên nhánh `feature/p3-task2-uc09-memory`**

```bash
git add agent/schema.sql agent/memory.py agent/tools/brand_memory.py agent/uc09.py agent/graph.py evals/cases/uc09/07-cross-session-memory.yaml evals/cases/uc09/08-delete-memory-item.yaml evals/uc09.py tests/test_memory.py tests/test_uc09.py tests/test_evals_uc09.py docs/roadmap/phase-3.md docs/superpowers/plans/2026-11-25-p3-task2-uc09-memory.md
git commit -m "feat(uc09): add long-term brand memory store, PII filter, tools and evals (#47)"
```
(Lưu ý: Hỏi người dùng và chờ đồng ý trước khi `git push` hoặc tạo PR).
