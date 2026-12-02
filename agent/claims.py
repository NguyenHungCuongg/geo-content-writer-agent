"""Schema, phân quyền K6 và logic phán quyết của UC-04: Fact-checker (Phase 2-3).

Bao gồm:
- Data models: Location, Evidence, ClaimVerdict, ClaimReport
- Multi-Agent K6 (D-23): AgentRoleSpec, WRITER_ROLE, FACT_CHECKER_ROLE, check_tool_permissions
- apply_evidence_rule: code tính lại verdict từ evidence, không tin kết luận của model
- blocking_claims: claim has_number có verdict khác supported, dùng khoá nút duyệt (Task 7, 8)
- report_feedback: mỗi claim cần sửa một dòng, đầu vào của revise_uc03 (Task 5)

Luật bằng chứng (roadmap Phase 2, Task 6 line 334):
- supported:    phía supports có ≥1 tier A hoặc ≥2 tier B khác domain,
                VÀ không có contradicts tier A/B.
- contradicted: phía contradicts đạt ngưỡng trên, phía supports không đạt.
- unverifiable: tất cả trường hợp còn lại.
- Tier C không bao giờ đủ. Tier brand theo quyết định D-08: đủ cho dữ kiện nội bộ
  của Skyveil (giá bán, thuộc tính sản phẩm, khu vực phục vụ), không đủ cho claim hiệu quả.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict

from agent.tools import Tool
from agent.trace import Tracer

# Nhận diện claim hiệu quả kỹ thuật (giảm nhiệt độ, tiết kiệm điện/chi phí, hệ số phản xạ/SRI)
# không được chứng minh chỉ bằng nguồn nội bộ brand kit (D-08).
EFFICACY_PATTERN = re.compile(
    r"("
    r"(?:giảm|hạ|thấp\s+hơn|mát\s+hơn|chênh\s+lệch)[^.;]*?"
    r"(?:\d+\s*(?:°\s*[cf]|độ\s*[cf]?|%))|"
    r"(?:tiết\s+kiệm|giảm)[^.;]*?\d+\s*%[^.;]*?(?:điện|năng\s+lượng|chi\s+phí|hoá\s+đơn)|"
    r"hệ\s+số\s+phản\s+xạ|độ\s+phản\s+xạ|\bsri\b"
    r")",
    re.IGNORECASE,
)


class Location(BaseModel):
    heading: str
    paragraph: int


class Evidence(BaseModel):
    chunk_id: str | None
    url: str
    quote: str
    trust_tier: Literal["A", "B", "C", "brand"]
    stance: Literal["supports", "contradicts"]


class ClaimVerdict(BaseModel):
    claim: str
    location: Location
    has_number: bool
    verdict: Literal["supported", "contradicted", "unverifiable"]
    evidence: list[Evidence]
    action: Literal["keep", "rewrite", "remove"]


class ClaimReport(BaseModel):
    claims: list[ClaimVerdict]
    round: int


# ---------------------------------------------------------------------------
# Multi-Agent K6: mô tả vai trò và kiểm soát quyền công cụ (D-23)
# ---------------------------------------------------------------------------


class AgentRoleSpec(BaseModel):
    """Đặc tả vai trò, quyền công cụ và schema giao tiếp của một agent (K6, D-23)."""

    model_config = ConfigDict(frozen=True)

    name: Literal["writer", "fact_checker"]
    title: str
    allowed_tools: frozenset[str]
    can_mutate_article: bool
    input_schema: str
    output_schema: str


WRITER_ROLE = AgentRoleSpec(
    name="writer",
    title="GEO Content Writer",
    allowed_tools=frozenset({"kb_search", "check_similarity", "brand_memory_read"}),
    can_mutate_article=True,
    input_schema="OutlinePlan + PromptSet",
    output_schema="Article",
)

FACT_CHECKER_ROLE = AgentRoleSpec(
    name="fact_checker",
    title="Independent Fact-Checker",
    allowed_tools=frozenset({"kb_search", "web_search", "fetch_url"}),
    can_mutate_article=False,
    input_schema="Article",
    output_schema="ClaimReport",
)


def check_tool_permissions(
    role: AgentRoleSpec,
    tools: Sequence[Tool],
    *,
    tracer: Tracer | None = None,
) -> None:
    """Kiểm tra quyền công cụ (least privilege) trước khi agent chạy.

    Nếu bất kỳ tool nào có tên nằm ngoài ``role.allowed_tools``:
    ghi trace ``decision`` với ``action="permission_denied"`` và ném ``PermissionError``.
    """
    unauthorized = [tool.name for tool in tools if tool.name not in role.allowed_tools]
    if not unauthorized:
        return

    for tool_name in unauthorized:
        if tracer is not None:
            tracer.log(
                "decision",
                action="permission_denied",
                agent=role.name,
                tool=tool_name,
                allowed_tools=sorted(role.allowed_tools),
            )

    names = ", ".join(unauthorized)
    allowed = ", ".join(sorted(role.allowed_tools))
    raise PermissionError(
        f"Agent '{role.name}' không có quyền dùng tool [{names}]; chỉ được phép [{allowed}]"
    )


# ---------------------------------------------------------------------------
# Hàm nội bộ
# ---------------------------------------------------------------------------


def _domain_of(url: str) -> str:
    """Trích domain từ URL (đã bỏ www. và dấu chấm cuối) để xác định nguồn độc lập."""
    try:
        host = urlparse(url).hostname or urlparse(url).netloc or url
    except Exception:
        host = url
    return host.lower().rstrip(".").removeprefix("www.")


def _is_efficacy_claim(claim: str) -> bool:
    """Kiểm tra claim có phải khẳng định về hiệu quả kỹ thuật (cần nguồn độc lập A/2B) hay không."""
    return bool(EFFICACY_PATTERN.search(claim))


def _meets_threshold(evidences: list[Evidence], *, allow_brand: bool = False) -> bool:
    """Kiểm tra một phía (supports hoặc contradicts) có đạt ngưỡng hay không.

    Ngưỡng: ≥1 tier A, hoặc ≥2 tier B từ domain khác nhau.
    Tier C không bao giờ đủ. Tier brand chỉ đủ khi allow_brand=True (thông tin nội bộ
    Skyveil, không phải claim hiệu quả kỹ thuật - D-08).
    """
    if any(e.trust_tier == "A" for e in evidences):
        return True

    tier_b = [e for e in evidences if e.trust_tier == "B"]
    if len({_domain_of(e.url) for e in tier_b}) >= 2:
        return True

    if allow_brand and any(
        e.trust_tier == "brand" and not e.url.endswith("#forbidden_claims")
        for e in evidences
    ):
        return True

    return False


# ---------------------------------------------------------------------------
# Hàm public
# ---------------------------------------------------------------------------


def apply_evidence_rule(
    v: ClaimVerdict, *, tracer: Tracer | None = None,
) -> ClaimVerdict:
    """Code tính lại ``verdict`` từ ``evidence``, không tin kết luận của model.

    Ghi trace ``decision`` với ``action="evidence_rule"`` khi verdict bị thay đổi
    so với giá trị model đã gán.
    """
    supports = [e for e in v.evidence if e.stance == "supports"]
    contradicts = [e for e in v.evidence if e.stance == "contradicts"]

    allow_brand = not _is_efficacy_claim(v.claim)
    sup_ok = _meets_threshold(supports, allow_brand=allow_brand)
    con_ok = _meets_threshold(contradicts, allow_brand=False)

    if sup_ok and not con_ok:
        new_verdict: Literal["supported", "contradicted", "unverifiable"] = "supported"
    elif con_ok and not sup_ok:
        new_verdict = "contradicted"
    else:
        # Cả hai đạt (mâu thuẫn) hoặc cả hai không đạt → unverifiable
        new_verdict = "unverifiable"

    # Xác định action dựa trên verdict mới
    if new_verdict == "supported":
        new_action: Literal["keep", "rewrite", "remove"] = "keep"
    elif new_verdict == "contradicted":
        new_action = "remove"
    else:
        new_action = "rewrite"

    old_verdict = v.verdict
    updated = v.model_copy(update={"verdict": new_verdict, "action": new_action})

    if old_verdict != new_verdict and tracer is not None:
        tracer.log(
            "decision",
            action="evidence_rule",
            claim=v.claim,
            old_verdict=old_verdict,
            new_verdict=new_verdict,
            new_action=new_action,
        )

    return updated


def blocking_claims(report: ClaimReport) -> list[ClaimVerdict]:
    """Claim ``has_number`` có verdict khác ``supported``.

    Task 7 và Task 8 dùng danh sách này để khoá nút duyệt (trả HTTP 409)
    khi bài còn claim số liệu chưa được chứng minh.
    """
    return [c for c in report.claims if c.has_number and c.verdict != "supported"]


def report_feedback(report: ClaimReport) -> list[str]:
    """Mỗi claim cần sửa → một dòng (vị trí, hành động, lý do, nguồn).

    Đầu vào của ``revise_uc03`` để Writer sửa bài theo phản hồi của Fact-checker.
    Chỉ lấy claim có ``has_number`` và verdict khác ``supported`` (blocking claims).
    """
    lines: list[str] = []
    for c in report.claims:
        if not c.has_number or c.verdict == "supported":
            continue

        sources = ", ".join(
            f"{e.url} (tier {e.trust_tier}, {e.stance})" for e in c.evidence
        ) or "không tìm thấy nguồn"

        if c.verdict == "contradicted":
            reason = "Số liệu bị nguồn tin cậy phản bác"
            action_text = "gỡ hoặc sửa lại theo nguồn chính xác"
        else:
            reason = "Không tìm được nguồn tin cậy chứng minh"
            action_text = "gỡ số liệu hoặc chuyển thành câu định tính"

        lines.append(
            f"[{c.location.heading}, đoạn {c.location.paragraph}] "
            f"{c.action.upper()}: \"{c.claim}\" — {reason}. "
            f"Nguồn: {sources}. Hành động: {action_text}."
        )
    return lines
