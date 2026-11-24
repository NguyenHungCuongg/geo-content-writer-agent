"""Unit tests cho bộ nhớ thương hiệu dài hạn (agent/memory.py) và công cụ brand_memory."""

from __future__ import annotations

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


def test_check_no_pii_catches_formatted_landline_cccd_and_bank_account():
    formatted_pii = [
        "Gọi máy bàn (028) 3812 3456 hoặc 024.3812.3456 để đặt lịch",
        "CCCD: 079 203 001 234 cấp tại TP.HCM",
        "Chuyển khoản STK Vietcombank: 1903 1234 5678 90",
    ]
    for text in formatted_pii:
        assert check_no_pii(text) != [], f"Không bắt được PII trong: {text}"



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


def test_brand_memory_tools_read_write_and_block_pii(tmp_path):
    from agent.tools.brand_memory import brand_memory_read_tool, brand_memory_write_tool
    from agent.trace import Tracer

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

