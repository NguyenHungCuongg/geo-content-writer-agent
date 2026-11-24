"""Công cụ đọc và ghi bộ nhớ thương hiệu dài hạn (Phase 3, Task 2 — UC-09, mục 4.1).

Bao gồm:
- brand_memory_read_tool (`brand_memory_read`): đọc các quy tắc, từ cấm, ghi chú biên tập đang hiệu lực
- brand_memory_write_tool (`brand_memory_write`): ghi mục bộ nhớ thương hiệu mới (tự chặn PII, TTL 90 ngày)
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from agent.memory import DEFAULT_TTL_DAYS, BrandMemoryStore, MemoryCategory, PIIError
from agent.tools import Tool
from agent.trace import Tracer


class BrandMemoryReadArgs(BaseModel):
    category: MemoryCategory | None = Field(
        default=None,
        description=(
            "Lọc theo danh mục bộ nhớ (style_rule, forbidden_term, terminology, "
            "product_fact, editorial_note); để trống để đọc toàn bộ mục đang hiệu lực"
        ),
    )
    query: str | None = Field(
        default=None,
        description="Từ khoá tìm kiếm trong key hoặc value của mục bộ nhớ (tuỳ chọn)",
    )


class BrandMemoryWriteArgs(BaseModel):
    category: MemoryCategory = Field(
        ...,
        description=(
            "Danh mục bộ nhớ: style_rule, forbidden_term, terminology, product_fact, editorial_note"
        ),
    )
    key: str = Field(
        ...,
        min_length=1,
        description="Từ khoá hoặc tên ngắn của quy tắc (ví dụ từ cấm 'giá rẻ')",
    )
    value: str = Field(
        ...,
        min_length=1,
        description="Nội dung chi tiết của quy tắc hoặc ghi chú biên tập",
    )
    ttl_days: int = Field(
        default=DEFAULT_TTL_DAYS,
        ge=1,
        le=365,
        description="Thời hạn lưu giữ tính theo ngày (mặc định 90 ngày)",
    )


def brand_memory_read_tool(store: BrandMemoryStore) -> Tool:
    def read_fn(args: BrandMemoryReadArgs) -> dict[str, Any]:
        items = store.list_all(category=args.category)
        if args.query and args.query.strip():
            q = args.query.strip().casefold()
            items = [
                it
                for it in items
                if q in it.key.casefold() or q in it.value.casefold()
            ]
        return {
            "count": len(items),
            "items": [it.model_dump(mode="json") for it in items],
            "voice_overrides": store.to_voice_overrides(),
        }

    return Tool(
        name="brand_memory_read",
        description=(
            "Đọc bộ nhớ thương hiệu dài hạn (các quy tắc biên tập, từ cấm bổ sung, thuật ngữ, "
            "thông tin sản phẩm đã được người duyệt ghi nhận từ các phiên trước)."
        ),
        args_model=BrandMemoryReadArgs,
        fn=read_fn,
        timeout_s=10.0,
        max_retries=1,
    )


def brand_memory_write_tool(
    store: BrandMemoryStore,
    *,
    run_id: str | None = None,
    tracer: Tracer | None = None,
) -> Tool:
    def write_fn(args: BrandMemoryWriteArgs) -> dict[str, Any]:
        try:
            item = store.put(
                args.category,
                args.key,
                args.value,
                source_run_id=run_id,
                ttl_days=args.ttl_days,
            )
        except PIIError as e:
            if tracer is not None:
                tracer.log(
                    "decision",
                    action="brand_memory_rejected_pii",
                    category=args.category,
                    key=args.key,
                    error=str(e),
                )
            raise

        if tracer is not None:
            tracer.log(
                "decision",
                action="brand_memory_saved",
                item_id=item.id,
                category=item.category,
                key=item.key,
                value=item.value,
            )
        return {"item": item.model_dump(mode="json")}

    return Tool(
        name="brand_memory_write",
        description=(
            "Ghi một quy tắc thương hiệu, từ cấm hoặc ghi chú biên tập vào bộ nhớ dài hạn "
            "(chỉ lưu thông tin thương hiệu, nghiêm cấm dữ liệu cá nhân PII)."
        ),
        args_model=BrandMemoryWriteArgs,
        fn=write_fn,
        timeout_s=10.0,
        max_retries=0,
    )
