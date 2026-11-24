"""Bộ nhớ thương hiệu dài hạn cho UC-09 (Phase 3, Task 2 — D-24).

Quy định lưu giữ (K4 mức Giỏi & tiêu chí 4, 5 của UC-09):
1. Không lưu dữ liệu cá nhân (PII): hàm deterministic `check_no_pii` chặn số điện thoại,
   email, số CCCD/CMND, số thẻ/tài khoản ngân hàng trước mọi thao tác ghi.
2. Thời hạn lưu giữ (TTL): mặc định 90 ngày (`expires_at`); truy vấn đọc tự động bỏ qua
   mục đã hết hạn; mục đã xoá không còn hiệu lực ở lần chạy tiếp theo.
"""

from __future__ import annotations

import json
import re
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable
from uuid import uuid4

from pydantic import BaseModel, Field

MemoryCategory = Literal[
    "style_rule",
    "forbidden_term",
    "terminology",
    "product_fact",
    "editorial_note",
]

VALID_CATEGORIES: tuple[MemoryCategory, ...] = (
    "style_rule",
    "forbidden_term",
    "terminology",
    "product_fact",
    "editorial_note",
)

DEFAULT_TTL_DAYS = 90

# Các mẫu nhận diện dữ liệu cá nhân (PII) bằng regex deterministic
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_VN_MOBILE_RE = re.compile(
    r"(?:(?<!\w)(?:\+84|84)[\s.-]?[35789]|(?<!\w)0[35789])(?:[\s.-]?\d){8}\b"
)
_VN_LANDLINE_RE = re.compile(r"(?<!\w)\(?02\d{1,2}\)?[\s.-]?\d{3,4}[\s.-]?\d{4}\b")
_CCCD_12_RE = re.compile(r"\b0\d{11}\b")
_LABELED_ID_RE = re.compile(
    r"(?:cccd|cmnd|căn\s+cước|chứng\s+minh(?:\s+nhân\s+dân)?)\s*[:#-]?\s*(?:\d[\s.-]?){8,11}\d\b",
    re.IGNORECASE,
)
_CARD_16_RE = re.compile(r"\b(?:\d{4}[\s-]){3}\d{4}\b|\b\d{16}\b")
_BANK_ACCOUNT_RE = re.compile(
    r"(?:stk|số\s+tài\s+khoản|tài\s+khoản\s+ngân\s+hàng)"
    r"(?:\s+[A-Za-zÀ-ỹ0-9]{1,20}){0,3}\s*[:#-]?\s*(?:\d[\s-]?){7,18}\d\b",
    re.IGNORECASE,
)

# Các mẫu phản hồi duyệt bài thông thường không phải quy tắc bộ nhớ dài hạn
_TRIVIAL_APPROVAL_RE = re.compile(
    r"^(?:auto[_\s-]?approve|đạt(?:\s+chuẩn|\s+yêu\s+cầu)?|ok|okay|đồng\s+ý(?:\s+xuất\s+bản|\s+duyệt)?"
    r"|duyệt(?:\s+bài|\s+sau\s+restart)?|tốt|chấp\s+nhận|approved?)[.!]*$",
    re.IGNORECASE,
)

# Mẫu trích từ cấm trong phản hồi biên tập: "không dùng từ 'giá rẻ'", "tránh cụm 'siêu rẻ'"
_FORBIDDEN_TERM_RE = re.compile(
    r"(?:không|tránh|cấm|bỏ|ngừng)\s+(?:được\s+)?"
    r"(?:dùng|sử\s+dụng|viết|đưa)?\s*"
    r"(?:từ|cụm(?:\s+từ)?|chữ)?\s*"
    r"['\"“”‘’]([^'\"“”‘’]{1,80})['\"“”‘’]",
    re.IGNORECASE,
)

_EDITORIAL_RULE_HINT_RE = re.compile(
    r"\b(?:luôn|không\s+được|bắt\s+buộc|quy\s+tắc|xưng\s+hô|thuật\s+ngữ|sản\s+phẩm\s+mới"
    r"|thay\s+bằng|tránh\s+dùng|ưu\s+tiên)\b",
    re.IGNORECASE,
)


class PIIError(ValueError):
    """Lỗi khi nội dung ghi vào bộ nhớ thương hiệu chứa dữ liệu cá nhân (PII)."""

    def __init__(self, reasons: list[str] | str):
        if isinstance(reasons, str):
            self.reasons = [reasons]
            msg = reasons
        else:
            self.reasons = list(reasons)
            msg = "Không được lưu dữ liệu cá nhân (PII) vào bộ nhớ thương hiệu: " + "; ".join(
                self.reasons
            )
        super().__init__(msg)


def check_no_pii(text: str) -> list[str]:
    """Kiểm tra `text` có chứa dữ liệu cá nhân (email, SĐT, CCCD/CMND, thẻ/tài khoản ngân hàng).

    Trả danh sách mô tả vi phạm; hợp lệ thì trả `[]`.
    """
    if not text:
        return []
    violations: list[str] = []

    if m := _EMAIL_RE.search(text):
        violations.append(f"phát hiện địa chỉ email ({m.group(0)})")
    if m := (_VN_MOBILE_RE.search(text) or _VN_LANDLINE_RE.search(text)):
        violations.append(f"phát hiện số điện thoại ({m.group(0).strip()})")
    if m := (_CCCD_12_RE.search(text) or _LABELED_ID_RE.search(text)):
        violations.append(f"phát hiện số CCCD/CMND ({m.group(0).strip()})")
    if m := (_CARD_16_RE.search(text) or _BANK_ACCOUNT_RE.search(text)):
        violations.append(f"phát hiện số thẻ/tài khoản ngân hàng ({m.group(0).strip()})")

    return violations


class BrandMemoryItem(BaseModel):
    id: str = Field(min_length=1, description="Mã định danh mục bộ nhớ, ví dụ mem-a1b2c3d4")
    category: MemoryCategory = Field(description="Danh mục bộ nhớ thương hiệu")
    key: str = Field(min_length=1, description="Từ khoá hoặc tên ngắn của quy tắc")
    value: str = Field(min_length=1, description="Nội dung quy tắc hoặc ghi chú biên tập")
    source_run_id: str | None = Field(default=None, description="Run ID tạo ra mục bộ nhớ này")
    created_at: str = Field(description="Thời điểm tạo (ISO 8601 UTC)")
    expires_at: str | None = Field(
        default=None,
        description="Thời điểm hết hạn (ISO 8601 UTC, mặc định 90 ngày)",
    )


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt
    except ValueError:
        return None


def _is_expired(item: BrandMemoryItem, now: datetime | None = None) -> bool:
    exp = _parse_iso(item.expires_at)
    if exp is None:
        return False
    ref = now or datetime.now(UTC)
    return exp <= ref


def _build_voice_overrides(items: list[BrandMemoryItem]) -> dict[str, list[str]]:
    extra_banned_words: list[str] = []
    extra_rules: list[str] = []
    seen_banned: set[str] = set()
    seen_rules: set[str] = set()

    for it in items:
        key_clean = it.key.strip()
        val_clean = it.value.strip()
        if it.category == "forbidden_term" and key_clean:
            norm_k = key_clean.casefold()
            if norm_k not in seen_banned:
                seen_banned.add(norm_k)
                extra_banned_words.append(key_clean)
        if val_clean:
            rule_text = (
                val_clean
                if key_clean.casefold() in val_clean.casefold()
                else f"{key_clean}: {val_clean}"
            )
            norm_r = rule_text.casefold()
            if norm_r not in seen_rules:
                seen_rules.add(norm_r)
                extra_rules.append(rule_text)

    return {
        "extra_banned_words": extra_banned_words,
        "extra_rules": extra_rules,
    }


@runtime_checkable
class BrandMemoryStore(Protocol):
    def list_all(self, *, category: str | None = None) -> list[BrandMemoryItem]: ...

    def get(self, item_id: str) -> BrandMemoryItem | None: ...

    def put(
        self,
        category: MemoryCategory,
        key: str,
        value: str,
        *,
        item_id: str | None = None,
        source_run_id: str | None = None,
        ttl_days: int = DEFAULT_TTL_DAYS,
    ) -> BrandMemoryItem: ...

    def delete(self, item_id: str) -> bool: ...

    def to_voice_overrides(self) -> dict[str, list[str]]: ...


class InMemoryBrandMemoryStore:
    """Kho bộ nhớ thương hiệu trong RAM, tự đồng bộ file JSON khi truyền `path`."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path is not None else None
        self._lock = threading.RLock()
        self._items: dict[str, BrandMemoryItem] = {}
        if self.path is not None and self.path.is_file():
            self._load()

    def _load(self) -> None:
        if self.path is None:
            return
        if not self.path.is_file():
            self._items = {}
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            loaded: dict[str, BrandMemoryItem] = {}
            if isinstance(raw, list):
                for entry in raw:
                    item = BrandMemoryItem.model_validate(entry)
                    loaded[item.id] = item
            self._items = loaded
        except (OSError, ValueError):
            pass

    def _save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            [it.model_dump(mode="json") for it in self._items.values()],
            ensure_ascii=False,
            indent=2,
        )
        tmp_path = self.path.with_name(f"{self.path.name}.tmp.{uuid4().hex[:8]}")
        tmp_path.write_text(payload + "\n", encoding="utf-8")
        tmp_path.replace(self.path)

    def list_all(self, *, category: str | None = None) -> list[BrandMemoryItem]:
        with self._lock:
            self._load()
            now = datetime.now(UTC)
            active = [
                it
                for it in self._items.values()
                if not _is_expired(it, now) and (category is None or it.category == category)
            ]
            return active

    def get(self, item_id: str) -> BrandMemoryItem | None:
        with self._lock:
            self._load()
            item = self._items.get(item_id)
            if item is None or _is_expired(item):
                return None
            return item

    def put(
        self,
        category: MemoryCategory,
        key: str,
        value: str,
        *,
        item_id: str | None = None,
        source_run_id: str | None = None,
        ttl_days: int = DEFAULT_TTL_DAYS,
    ) -> BrandMemoryItem:
        if category not in VALID_CATEGORIES:
            raise ValueError(f"Danh mục bộ nhớ không hợp lệ: {category}")
        clean_key = key.strip()
        clean_val = value.strip()
        if not clean_key or not clean_val:
            raise ValueError("key và value của bộ nhớ thương hiệu không được rỗng")

        violations = check_no_pii(f"{clean_key}\n{clean_val}")
        if violations:
            raise PIIError(violations)

        with self._lock:
            self._load()
            now = datetime.now(UTC)
            resolved_id = item_id
            if resolved_id is None:
                for existing in self._items.values():
                    if (
                        existing.category == category
                        and existing.key.strip().casefold() == clean_key.casefold()
                    ):
                        resolved_id = existing.id
                        break
            if resolved_id is None:
                resolved_id = f"mem-{uuid4().hex[:8]}"

            expires = now + timedelta(days=ttl_days)
            item = BrandMemoryItem(
                id=resolved_id,
                category=category,
                key=clean_key,
                value=clean_val,
                source_run_id=source_run_id,
                created_at=now.isoformat(),
                expires_at=expires.isoformat(),
            )
            self._items[resolved_id] = item
            self._save()
            return item

    def delete(self, item_id: str) -> bool:
        with self._lock:
            self._load()
            if item_id not in self._items:
                return False
            del self._items[item_id]
            self._save()
            return True

    def to_voice_overrides(self) -> dict[str, list[str]]:
        return _build_voice_overrides(self.list_all())


def _iso_str(val: Any) -> str | None:
    if val is None:
        return None
    if hasattr(val, "isoformat"):
        return val.isoformat()
    return str(val)


class PgBrandMemoryStore:
    """Kho bộ nhớ thương hiệu lưu trong bảng `brand_memories` của Postgres."""

    def __init__(self, conn: Any):
        self.conn = conn

    def _row_to_item(self, row: tuple[Any, ...]) -> BrandMemoryItem:
        return BrandMemoryItem(
            id=str(row[0]),
            category=row[1],
            key=str(row[2]),
            value=str(row[3]),
            source_run_id=str(row[4]) if row[4] is not None else None,
            created_at=_iso_str(row[5]) or datetime.now(UTC).isoformat(),
            expires_at=_iso_str(row[6]),
        )

    def list_all(self, *, category: str | None = None) -> list[BrandMemoryItem]:
        if category is not None:
            rows = self.conn.execute(
                """
                SELECT id, category, key, value, source_run_id, created_at, expires_at
                FROM brand_memories
                WHERE (expires_at IS NULL OR expires_at > now())
                  AND category = %s
                ORDER BY created_at ASC, id ASC
                """,
                (category,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                """
                SELECT id, category, key, value, source_run_id, created_at, expires_at
                FROM brand_memories
                WHERE (expires_at IS NULL OR expires_at > now())
                ORDER BY created_at ASC, id ASC
                """
            ).fetchall()
        return [self._row_to_item(r) for r in rows]

    def get(self, item_id: str) -> BrandMemoryItem | None:
        row = self.conn.execute(
            """
            SELECT id, category, key, value, source_run_id, created_at, expires_at
            FROM brand_memories
            WHERE id = %s AND (expires_at IS NULL OR expires_at > now())
            """,
            (item_id,),
        ).fetchone()
        return self._row_to_item(row) if row is not None else None

    def put(
        self,
        category: MemoryCategory,
        key: str,
        value: str,
        *,
        item_id: str | None = None,
        source_run_id: str | None = None,
        ttl_days: int = DEFAULT_TTL_DAYS,
    ) -> BrandMemoryItem:
        if category not in VALID_CATEGORIES:
            raise ValueError(f"Danh mục bộ nhớ không hợp lệ: {category}")
        clean_key = key.strip()
        clean_val = value.strip()
        if not clean_key or not clean_val:
            raise ValueError("key và value của bộ nhớ thương hiệu không được rỗng")

        violations = check_no_pii(f"{clean_key}\n{clean_val}")
        if violations:
            raise PIIError(violations)

        resolved_id = item_id
        if resolved_id is None:
            existing = self.conn.execute(
                """
                SELECT id FROM brand_memories
                WHERE category = %s AND lower(key) = lower(%s)
                LIMIT 1
                """,
                (category, clean_key),
            ).fetchone()
            if existing is not None:
                resolved_id = str(existing[0])
        if resolved_id is None:
            resolved_id = f"mem-{uuid4().hex[:8]}"

        now = datetime.now(UTC)
        expires = now + timedelta(days=ttl_days)
        row = self.conn.execute(
            """
            INSERT INTO brand_memories (
                id, category, key, value, source_run_id, created_at, expires_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                category = EXCLUDED.category,
                key = EXCLUDED.key,
                value = EXCLUDED.value,
                source_run_id = COALESCE(EXCLUDED.source_run_id, brand_memories.source_run_id),
                created_at = EXCLUDED.created_at,
                expires_at = EXCLUDED.expires_at
            RETURNING id, category, key, value, source_run_id, created_at, expires_at
            """,
            (resolved_id, category, clean_key, clean_val, source_run_id, now, expires),
        ).fetchone()
        return self._row_to_item(row)

    def delete(self, item_id: str) -> bool:
        cur = self.conn.execute("DELETE FROM brand_memories WHERE id = %s", (item_id,))
        return (cur.rowcount or 0) > 0

    def to_voice_overrides(self) -> dict[str, list[str]]:
        return _build_voice_overrides(self.list_all())


def extract_memory_from_feedback(reason: str) -> list[tuple[MemoryCategory, str, str]]:
    """Trích quy tắc biên tập hoặc từ cấm từ phản hồi duyệt bài của con người.

    Ví dụ:
        "Không dùng từ 'giá rẻ', dùng 'chi phí hợp lý'"
        -> [("forbidden_term", "giá rẻ", "Không dùng từ 'giá rẻ', dùng 'chi phí hợp lý'")]
    """
    clean = " ".join(reason.strip().split())
    if not clean or _TRIVIAL_APPROVAL_RE.match(clean):
        return []

    results: list[tuple[MemoryCategory, str, str]] = []
    seen_terms: set[str] = set()

    for match in _FORBIDDEN_TERM_RE.finditer(clean):
        term = match.group(1).strip()
        if term and term.casefold() not in seen_terms:
            seen_terms.add(term.casefold())
            results.append(("forbidden_term", term, clean))

    if results:
        return results

    if _EDITORIAL_RULE_HINT_RE.search(clean):
        words = clean.split()
        short_key = " ".join(words[:5]).rstrip(".,;:")
        results.append(("editorial_note", short_key or "ghi chú biên tập", clean))

    return results
