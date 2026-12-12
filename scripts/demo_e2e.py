"""Kịch bản demo E2E tự động cho Skyveil Studio bằng Playwright (phục vụ quay OBS).

Nguyên tắc trình chiếu:
- Chỉ hiển thị duy nhất trang web Skyveil Studio (không chèn HUD/overlay/chú thích vào DOM,
  không mở DevTools, ẩn thanh thông báo tự động hóa của Chrome).
- Toàn bộ hướng dẫn và mốc phân cảnh chỉ in ra terminal để người quay theo dõi.

Ví dụ chạy:
    # 1. Đảm bảo hạ tầng + backend + frontend đang chạy:
    #    docker compose up -d
    #    .venv\\Scripts\\uvicorn.exe app.backend.main:app --reload
    #    cd app/frontend && npm run dev
    #
    # 2. Quay nhanh toàn bộ luồng nghiệp vụ (~2-3 phút, dùng run đã có + chạy trực tiếp PII/CRUD):
    #    .venv\\Scripts\\python.exe scripts/demo_e2e.py --mode quick --kiosk
    #
    # 3. Quay live toàn bộ agent thật (UC-01 -> UC-02 -> UC-03 -> 1-click UC-04 -> UC-09):
    #    .venv\\Scripts\\python.exe scripts/demo_e2e.py --mode live --kiosk
    #
    # 4. Quay từng phân cảnh riêng (tiện ghép video nhóm 5 thành viên):
    #    .venv\\Scripts\\python.exe scripts/demo_e2e.py --mode live --scenes studio,editorial
"""

from __future__ import annotations

import argparse
import re
import sys
import time
import urllib.error
import urllib.request
from typing import Any

from playwright.sync_api import Browser, BrowserContext, Locator, Page, Playwright, sync_playwright

ALL_SCENES: tuple[str, ...] = (
    "overview",
    "brand",
    "memory",
    "research",
    "studio",
    "editorial",
    "activity",
    "quality",
    "settings",
)

HEX_RUN_ID_RE = re.compile(r"^[0-9a-f]{32}$")

DEMO_PII_KEY = "liên hệ duyệt giá"
DEMO_PII_VALUE = "Gọi anh Nam 0901234567 hoặc email nam@gmail.com để xác nhận báo giá"
DEMO_RULE_KEY = "chi phí hợp lý (demo)"
DEMO_RULE_VALUE = "Không dùng từ 'giá rẻ', luôn thay bằng 'chi phí hợp lý theo m²'"

DEMO_STANDALONE_FACTCHECK_TITLE = "Kiểm tra số liệu quảng cáo sơn chống nóng"
DEMO_STANDALONE_FACTCHECK_MD = (
    "## Hiệu quả chống nóng\n\n"
    "Sơn chống nóng mái tôn Skyveil R200 giúp giảm 85% hóa đơn tiền điện mỗi tháng cho mọi nhà phố "
    "và được Bộ Xây dựng chứng nhận thương hiệu số 1 Việt Nam.\n"
)


class DemoRunner:
    """Điều khiển trình duyệt tự nhiên để quay OBS (không chèn phần tử nào vào DOM)."""

    def __init__(
        self,
        page: Page,
        *,
        base_url: str,
        mode: str,
        pace: float,
        timeout_s: int,
        run_campaign: bool,
        standalone_check: bool,
    ) -> None:
        self.page = page
        self.base_url = base_url.rstrip("/")
        self.mode = mode
        self.pace = max(0.25, pace)
        self.timeout_ms = max(15, timeout_s) * 1000
        self.run_campaign = run_campaign
        self.standalone_check = standalone_check

    # ------------------------------------------------------------------ Helpers

    def log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        print(f"[{ts}] {msg}", flush=True)

    def dwell(self, seconds: float) -> None:
        time.sleep(max(0.1, seconds * self.pace))

    def smooth_scroll_to(self, y: int) -> None:
        self.page.evaluate(
            "(top) => window.scrollTo({ top, behavior: 'smooth' })",
            y,
        )
        self.dwell(0.9)

    def smooth_scroll_locator(self, locator: Locator, pause_s: float = 1.4) -> None:
        locator.first.scroll_into_view_if_needed()
        self.dwell(pause_s)

    def scroll_page_preview(self, steps: int = 2, step_px: int = 520, pause_s: float = 1.4) -> None:
        for idx in range(1, steps + 1):
            self.smooth_scroll_to(idx * step_px)
            self.dwell(pause_s)

    def click_sidebar(self, label: str) -> None:
        btn = self.page.locator("button.sidebar__item", has_text=label).first
        btn.wait_for(state="visible", timeout=10_000)
        btn.click()
        self.smooth_scroll_to(0)
        self.dwell(1.0)

    def click_tab(self, pattern: str) -> None:
        tab = self.page.get_by_role("tab", name=re.compile(pattern)).first
        tab.wait_for(state="visible", timeout=10_000)
        tab.click()
        self.dwell(0.9)

    def type_human(self, locator: Locator, text: str, delay_ms: int = 18) -> None:
        locator.click()
        locator.fill("")
        locator.press_sequentially(text, delay=max(4, int(delay_ms * self.pace)))

    def wait_for_either(
        self,
        success_locator: Locator,
        error_locator: Locator,
        *,
        label: str,
    ) -> bool:
        """Chờ tác vụ agent hoàn tất hoặc hiện lỗi. Trả True nếu thành công."""
        deadline = time.monotonic() + (self.timeout_ms / 1000.0)
        self.log(f"  -> Đang chờ kết quả live: {label} (tối đa {int(self.timeout_ms / 1000)}s)...")
        while time.monotonic() < deadline:
            if success_locator.count() > 0 and success_locator.first.is_visible():
                self.log(f"  -> Hoàn tất: {label}")
                return True
            if error_locator.count() > 0 and error_locator.first.is_visible():
                err_txt = error_locator.first.inner_text().strip().splitlines()[0]
                self.log(f"  -> Gặp lỗi khi chạy {label}: {err_txt}")
                return False
            time.sleep(0.5)
        self.log(f"  -> Hết thời gian chờ {label}.")
        return False

    def open_historical_by_label(self, business_label: str) -> bool:
        """Mở lại phiên gần nhất thành công (mã hex 32 ký tự) từ Nhật ký hoạt động."""
        self.click_sidebar("Nhật ký hoạt động")
        rows = self.page.locator("tbody tr")
        count = rows.count()
        for i in range(count):
            row = rows.nth(i)
            text = row.inner_text()
            if business_label not in text:
                continue
            if "Hoàn tất" not in text and "Chờ duyệt" not in text:
                continue
            code_el = row.locator("code[title]").first
            if code_el.count() == 0:
                continue
            full_id = (code_el.get_attribute("title") or "").strip()
            if not HEX_RUN_ID_RE.match(full_id):
                continue
            open_btn = row.locator("button.link").first
            open_btn.click()
            self.dwell(1.5)
            return True
        return False

    # ------------------------------------------------------------------ Scenes

    def scene_overview(self) -> None:
        self.log("[1/9] TỔNG QUAN — Dashboard điều hành tòa soạn Skyveil")
        self.page.goto(f"{self.base_url}/#overview", wait_until="networkidle")
        self.page.locator(".kpi-card").first.wait_for(state="visible", timeout=15_000)
        self.dwell(2.2)
        self.scroll_page_preview(steps=1, step_px=420, pause_s=1.5)
        self.smooth_scroll_to(0)
        self.dwell(1.0)

    def scene_brand(self) -> None:
        self.log("[2/9] THƯƠNG HIỆU — Hồ sơ chuẩn Skyveil & Phân tích Brief (UC-01)")
        self.click_sidebar("Thương hiệu")

        # 1. Xem Hồ sơ chuẩn Skyveil (Brand Kit YAML)
        self.click_tab("Hồ sơ chuẩn Skyveil")
        self.dwell(1.4)
        self.scroll_page_preview(steps=2, step_px=520, pause_s=1.3)
        self.smooth_scroll_to(0)

        # 2. Phân tích Brief & Sinh bộ câu hỏi
        self.click_tab("Phân tích Brief")
        sample_btn = self.page.get_by_role("button", name=re.compile("Nạp brief mẫu Skyveil"))
        sample_btn.click()
        self.dwell(1.2)

        if self.mode == "live":
            self.page.get_by_role("button", name=re.compile("Phân tích & Sinh bộ câu hỏi")).click()
            ok = self.wait_for_either(
                self.page.locator("h2", has_text="Bộ câu hỏi khách hàng"),
                self.page.locator(".telemetry-rail .alert--error"),
                label="Phân tích Brief & Bộ câu hỏi (UC-01)",
            )
            if ok:
                self.smooth_scroll_locator(
                    self.page.locator("h2", has_text="Hồ sơ thương hiệu:"), 1.8
                )
                self.smooth_scroll_locator(
                    self.page.locator("h2", has_text="Bộ câu hỏi khách hàng"), 1.8
                )
                intent_select = self.page.locator("label.filter-bar select").first
                if intent_select.is_visible():
                    intent_select.select_option("commercial")
                    self.dwell(1.2)
                    intent_select.select_option("all")
                    self.dwell(1.0)
        else:
            if self.open_historical_by_label("Phân tích thương hiệu"):
                if self.page.locator("h2", has_text="Bộ câu hỏi khách hàng").count() > 0:
                    self.smooth_scroll_locator(
                        self.page.locator("h2", has_text="Hồ sơ thương hiệu:"), 1.6
                    )
                    self.smooth_scroll_locator(
                        self.page.locator("h2", has_text="Bộ câu hỏi khách hàng"), 1.6
                    )

    def scene_memory(self) -> None:
        self.log("[3/9] BỘ NHỚ THƯƠNG HIỆU — Chặn PII (422) & CRUD TTL 90 ngày (UC-09 K4)")
        self.click_sidebar("Thương hiệu")
        self.click_tab("Quy tắc & Bộ nhớ")
        self.dwell(1.2)

        # 1. Thử lưu dữ liệu chứa PII -> hệ thống chặn
        self.page.get_by_role("button", name=re.compile("Thêm quy tắc")).click()
        self.dwell(0.6)
        self.page.locator("#mem-category").select_option("editorial_note")
        self.type_human(self.page.locator("#mem-key"), DEMO_PII_KEY)
        self.type_human(self.page.locator("#mem-value"), DEMO_PII_VALUE, delay_ms=12)
        self.dwell(0.8)
        self.page.get_by_role("button", name=re.compile("Lưu vào bộ nhớ")).click()
        self.page.locator(".brand-memory-panel .alert--error").wait_for(
            state="visible", timeout=10_000
        )
        self.dwell(2.2)

        # 2. Lưu quy tắc hợp lệ -> thành công
        self.page.locator("#mem-category").select_option("forbidden_term")
        self.type_human(self.page.locator("#mem-key"), DEMO_RULE_KEY)
        self.type_human(self.page.locator("#mem-value"), DEMO_RULE_VALUE, delay_ms=12)
        self.dwell(0.8)
        self.page.get_by_role("button", name=re.compile("Lưu vào bộ nhớ")).click()
        self.page.locator(".brand-memory-panel .alert--success").wait_for(
            state="visible", timeout=10_000
        )
        self.dwell(1.8)

        # 3. Xoá quy tắc demo để chứng minh mục đã xoá mất hiệu lực & giữ kho sạch
        demo_row = self.page.locator(".brand-memory-panel tbody tr", has_text=DEMO_RULE_KEY).first
        if demo_row.count() > 0:
            self.smooth_scroll_locator(demo_row, 1.2)
            demo_row.get_by_role("button", name=re.compile("Xoá")).click()
            self.dwell(1.6)

    def scene_research(self) -> None:
        self.log("[4/9] NGHIÊN CỨU — Nguồn tin cậy Allowlist & Báo cáo RAG có trích dẫn (UC-02)")
        self.click_sidebar("Nghiên cứu")

        # 1. Xem bảng Allowlist Tier A/B/C
        self.click_tab("Nguồn tin cậy")
        self.dwell(2.0)

        # 2. Nghiên cứu nguồn & kho tri thức
        self.click_tab("Nghiên cứu chủ đề")
        self.dwell(1.0)
        if self.mode == "live":
            self.page.get_by_role("button", name=re.compile("Bắt đầu nghiên cứu")).click()
            ok = self.wait_for_either(
                self.page.locator("h2", has_text="Báo cáo nghiên cứu:"),
                self.page.locator(".telemetry-rail .alert--error"),
                label="Nghiên cứu nguồn tin (UC-02)",
            )
            if ok:
                self.smooth_scroll_locator(
                    self.page.locator("h2", has_text="Báo cáo nghiên cứu:"), 1.6
                )
                self.scroll_page_preview(steps=2, step_px=520, pause_s=1.5)
        else:
            if self.open_historical_by_label("Nghiên cứu nguồn tin"):
                if self.page.locator("h2", has_text="Báo cáo nghiên cứu:").count() > 0:
                    self.smooth_scroll_locator(
                        self.page.locator("h2", has_text="Báo cáo nghiên cứu:"), 1.6
                    )
                    self.scroll_page_preview(steps=2, step_px=500, pause_s=1.4)

    def scene_studio(self) -> None:
        self.log("[5/9] TÒA SOẠN (SOẠN BÀI) — Viết bài GEO (UC-03) & Kiểm chứng 1-click (UC-04)")
        self.click_sidebar("Soạn bài")
        self.dwell(1.2)

        article_ready = self.page.locator("article.article-body").count() > 0

        if self.mode == "live":
            # Chọn bộ câu hỏi từ dropdown nếu chưa có sẵn
            prompt_select = self.page.locator("#studio-prompt-source")
            write_btn_missing = (
                self.page.locator("button:has-text('Tạo bản thảo GEO')").count() == 0
            )
            if prompt_select.count() > 0 and write_btn_missing:
                options = prompt_select.locator("option")
                if options.count() > 1:
                    val = options.nth(1).get_attribute("value") or ""
                    if val:
                        prompt_select.select_option(val)
                        self.dwell(1.2)

            write_btn = self.page.get_by_role("button", name=re.compile("Tạo bản thảo GEO"))
            if write_btn.count() > 0 and write_btn.is_enabled():
                write_btn.click()
                article_ready = self.wait_for_either(
                    self.page.locator("article.article-body"),
                    self.page.locator(".studio-rail .alert--error"),
                    label="Soạn bài GEO (UC-03)",
                )
        else:
            if not article_ready and self.open_historical_by_label("Soạn bài GEO"):
                article_ready = self.page.locator("article.article-body").count() > 0

        # Tương tác bấm vào câu trích dẫn tô sáng để hiện nguồn [n]
        if article_ready:
            self.smooth_scroll_locator(self.page.locator("article.article-body"), 1.5)
            cited = self.page.locator("mark.cited")
            for idx in range(min(2, cited.count())):
                cited.nth(idx).scroll_into_view_if_needed()
                cited.nth(idx).click()
                self.dwell(1.6)

            # 1-click Kiểm chứng sự thật ngay trên bài vừa viết (UC-03 -> UC-04)
            self.smooth_scroll_to(0)
            factcheck_btn = self.page.get_by_role(
                "button", name=re.compile("Kiểm chứng sự thật bài này")
            )
            if self.mode == "live" and factcheck_btn.count() > 0 and factcheck_btn.is_enabled():
                factcheck_btn.click()
                ok = self.wait_for_either(
                    self.page.locator("section.uc04-panel"),
                    self.page.locator(".studio-rail .alert--error"),
                    label="Kiểm chứng sự thật 1-click (UC-04)",
                )
                if ok:
                    self.dwell(1.8)
                    self.scroll_page_preview(steps=2, step_px=480, pause_s=1.4)
                    # Mở tab Trace & Trích dẫn ngay trong Tòa soạn
                    self.smooth_scroll_to(0)
                    trace_tab = self.page.get_by_role("tab", name=re.compile("Trace & Trích dẫn"))
                    if trace_tab.count() > 0:
                        trace_tab.click()
                        self.dwell(2.0)

        # Kiểm chứng bản thảo dán tay (khi ở chế độ quick hoặc bật --standalone-check)
        has_uc04 = self.page.locator("section.uc04-panel").count() > 0
        if self.standalone_check or (self.mode == "quick" and not has_uc04):
            if self.mode == "quick" and self.open_historical_by_label("Kiểm chứng sự thật"):
                if self.page.locator("section.uc04-panel").count() > 0:
                    self.smooth_scroll_locator(self.page.locator("section.uc04-panel"), 1.8)
                    self.scroll_page_preview(steps=1, step_px=450, pause_s=1.4)
            elif self.standalone_check:
                self.click_tab("Kiểm chứng bản thảo")
                self.type_human(self.page.locator("#check-title"), DEMO_STANDALONE_FACTCHECK_TITLE)
                self.page.locator("#check-markdown").fill(DEMO_STANDALONE_FACTCHECK_MD)
                self.dwell(1.0)
                self.page.get_by_role("button", name="Kiểm chứng sự thật", exact=True).click()
                self.wait_for_either(
                    self.page.locator("section.uc04-panel"),
                    self.page.locator(".studio-rail .alert--error"),
                    label="Kiểm chứng bản thảo bẫy số liệu (UC-04)",
                )
                self.dwell(2.0)

    def scene_editorial(self) -> None:
        self.log("[6/9] KẾ HOẠCH & DUYỆT BÀI — Lịch 4 tuần & Cổng phê duyệt (UC-09 K5)")
        self.click_sidebar("Kế hoạch & Duyệt bài")
        self.click_tab("Hàng chờ duyệt")
        self.dwell(1.2)

        open_gate_btn = self.page.get_by_role("button", name=re.compile("Mở cổng duyệt")).first
        if open_gate_btn.count() > 0:
            open_gate_btn.click()
            self.dwell(1.8)
            gate = self.page.locator(".approval-gate")
            if gate.count() > 0:
                self.smooth_scroll_locator(gate, 2.2)
                self.scroll_page_preview(steps=1, step_px=480, pause_s=1.4)
                return

        self.click_tab("Lịch biên tập 4 tuần")
        self.dwell(1.0)
        if self.mode == "live" and self.run_campaign:
            self.page.get_by_role("button", name=re.compile("Nạp brief đầy đủ Skyveil")).click()
            self.dwell(0.8)
            start_camp = self.page.get_by_role(
                "button", name=re.compile("Lập kế hoạch & Khởi chạy 8 bài")
            )
            start_camp.click()
            ok = self.wait_for_either(
                self.page.locator(".approval-gate"),
                self.page.locator(".telemetry-rail .alert--error"),
                label="Chiến dịch 4 tuần dừng ở Cổng duyệt (UC-09)",
            )
            if ok:
                self.smooth_scroll_locator(self.page.locator(".approval-gate"), 2.2)
        else:
            if self.open_historical_by_label("Chiến dịch 4 tuần"):
                self.dwell(1.8)
                self.scroll_page_preview(steps=2, step_px=500, pause_s=1.4)

    def scene_activity(self) -> None:
        self.log("[7/9] NHẬT KÝ HOẠT ĐỘNG — Trace Inspector & Tra ngược trích dẫn (HR-05 / K8)")
        self.click_sidebar("Nhật ký hoạt động")
        self.dwell(1.4)

        # Lọc thử theo nghiệp vụ rồi trả lại Tất cả
        filter_sel = self.page.locator('select[aria-label="Lọc theo nghiệp vụ"]')
        if filter_sel.count() > 0:
            filter_sel.select_option("uc03")
            self.dwell(1.0)
            filter_sel.select_option("all")
            self.dwell(1.0)

        # Tìm dòng đầu tiên có run_id hex 32 ký tự (ưu tiên uc03/uc09/uc02 để có citation lineage)
        rows = self.page.locator("tbody tr")
        chosen_row: Locator | None = None
        for preferred in ("Soạn bài GEO", "Chiến dịch 4 tuần", "Nghiên cứu nguồn tin", ""):
            for i in range(rows.count()):
                row = rows.nth(i)
                if preferred and preferred not in row.inner_text():
                    continue
                code_el = row.locator("code[title]").first
                if code_el.count() == 0:
                    continue
                full_id = (code_el.get_attribute("title") or "").strip()
                if HEX_RUN_ID_RE.match(full_id):
                    chosen_row = row
                    break
            if chosen_row is not None:
                break

        if chosen_row is not None:
            chosen_row.get_by_role("button", name=re.compile("Xem Trace")).click()
            inspector = self.page.locator(".trace-inspector")
            inspector.wait_for(state="visible", timeout=10_000)
            self.smooth_scroll_locator(inspector, 2.0)
            self.scroll_page_preview(steps=2, step_px=520, pause_s=1.5)
            first_ev = inspector.locator("details.trace-event-card summary").first
            if first_ev.count() > 0:
                first_ev.scroll_into_view_if_needed()
                first_ev.click()
                self.dwell(1.5)

    def scene_quality(self) -> None:
        self.log("[8/9] CHẤT LƯỢNG & AN TOÀN — Eval 5 UC, 7 Kịch bản tấn công & Regression (K7/K8)")
        self.click_sidebar("Chất lượng & An toàn")
        self.page.locator(".eval-dashboard").wait_for(state="visible", timeout=10_000)
        self.dwell(1.8)
        self.scroll_page_preview(steps=3, step_px=540, pause_s=1.6)
        self.smooth_scroll_to(0)
        self.dwell(1.0)

    def scene_settings(self) -> None:
        self.log("[9/9] CẤU HÌNH & QUY CHUẨN — Guardrails & Công tắc Ánh xạ UC")
        self.click_sidebar("Cấu hình & Quy chuẩn")
        self.dwell(1.8)
        self.scroll_page_preview(steps=1, step_px=420, pause_s=1.4)

        # Bật công tắc Hiện ánh xạ UC để trình diễn đối chiếu tiêu chí SE373
        toggle = self.page.locator("label.uc-toggle input[type='checkbox']").last
        if toggle.count() > 0 and not toggle.is_checked():
            toggle.click()
            self.dwell(1.6)

        # Quay về Tổng quan làm cảnh kết thúc đẹp (có badge ánh xạ UC)
        self.click_sidebar("Tổng quan")
        self.dwell(2.2)

    def run_scenes(self, scenes: list[str]) -> None:
        dispatch = {
            "overview": self.scene_overview,
            "brand": self.scene_brand,
            "memory": self.scene_memory,
            "research": self.scene_research,
            "studio": self.scene_studio,
            "editorial": self.scene_editorial,
            "activity": self.scene_activity,
            "quality": self.scene_quality,
            "settings": self.scene_settings,
        }
        for name in scenes:
            dispatch[name]()


def check_endpoint(url: str, label: str) -> None:
    try:
        with urllib.request.urlopen(url, timeout=4) as resp:
            if resp.status >= 400:
                raise RuntimeError(f"HTTP {resp.status}")
    except (urllib.error.URLError, TimeoutError, RuntimeError) as exc:
        print(
            f"[LỖI] Không kết nối được {label} ({url}): {exc}\n"
            "Hãy đảm bảo cả backend và frontend đều đang chạy:\n"
            "  1) docker compose up -d\n"
            "  2) .venv\\Scripts\\uvicorn.exe app.backend.main:app --reload\n"
            "  3) cd app/frontend && npm run dev",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc


def launch_clean_browser(
    pw: Playwright, *, kiosk: bool, width: int, height: int, headless: bool
) -> tuple[Browser, BrowserContext]:
    """Mở Chrome sạch để quay OBS: không infobar tự động hóa, hỗ trợ --kiosk toàn màn hình."""
    launch_args = [
        "--disable-infobars",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    if kiosk and not headless:
        launch_args.append("--kiosk")
    elif not headless:
        launch_args.append(f"--window-size={width},{height}")

    last_err: Exception | None = None
    browser: Browser | None = None
    for channel in ("chrome", "msedge", None):
        try:
            kwargs: dict[str, Any] = {
                "headless": headless,
                "args": launch_args,
                "ignore_default_args": ["--enable-automation"],
            }
            if channel is not None:
                kwargs["channel"] = channel
            browser = pw.chromium.launch(**kwargs)
            break
        except Exception as exc:
            last_err = exc
    if browser is None:
        raise RuntimeError(f"Không mở được trình duyệt Playwright: {last_err}")

    viewport = None if (kiosk and not headless) else {"width": width, "height": height}
    context = browser.new_context(viewport=viewport, locale="vi-VN")
    return browser, context


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Demo E2E tự động Skyveil Studio bằng Playwright (sạch màn hình để quay OBS)."
    )
    parser.add_argument("--url", default="http://localhost:5173", help="URL frontend Vite")
    parser.add_argument("--backend", default="http://localhost:8000", help="URL backend FastAPI")
    parser.add_argument(
        "--mode",
        choices=("quick", "live"),
        default="quick",
        help="quick: chạy thao tác nhanh + phát lại run đã có; live: gọi agent Gemini thật",
    )
    parser.add_argument(
        "--scenes",
        default="all",
        help=f"Danh sách phân cảnh cách nhau bởi dấu phẩy hoặc 'all' ({','.join(ALL_SCENES)})",
    )
    parser.add_argument(
        "--kiosk",
        action="store_true",
        help="Mở toàn màn hình không thanh địa chỉ/tab (chỉ có duy nhất trang web để quay OBS)",
    )
    parser.add_argument(
        "--width", type=int, default=1440, help="Chiều rộng cửa sổ (khi không dùng --kiosk)"
    )
    parser.add_argument(
        "--height", type=int, default=900, help="Chiều cao cửa sổ (khi không dùng --kiosk)"
    )
    parser.add_argument(
        "--pace", type=float, default=1.0, help="Hệ số tốc độ dừng (1.0 chuẩn, 1.4 chậm hơn)"
    )
    parser.add_argument(
        "--timeout", type=int, default=180, help="Giới hạn chờ mỗi lần chạy agent live (giây)"
    )
    parser.add_argument(
        "--run-campaign",
        action="store_true",
        help="Trong mode live, khởi chạy chiến dịch 4 tuần UC-09 mới nếu chưa có bài chờ duyệt",
    )
    parser.add_argument(
        "--standalone-check",
        action="store_true",
        help="Chạy thêm phần dán bài bẫy số liệu thủ công ở tab Kiểm chứng bản thảo",
    )
    parser.add_argument(
        "--wait-enter",
        action="store_true",
        help="Tạm dừng ở terminal chờ bạn bấm Enter sau khi bấm Start Recording trên OBS",
    )
    parser.add_argument(
        "--countdown",
        type=int,
        default=3,
        help="Đếm ngược (giây) ở terminal trước khi bắt đầu thao tác (mặc định 3s)",
    )
    parser.add_argument("--headless", action="store_true", help="Chạy ẩn để tự kiểm thử script")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.scenes.strip().lower() == "all":
        scenes = list(ALL_SCENES)
    else:
        scenes = [s.strip().lower() for s in args.scenes.split(",") if s.strip()]
        unknown = [s for s in scenes if s not in ALL_SCENES]
        if unknown:
            print(
                f"[LỖI] Phân cảnh không hợp lệ: {', '.join(unknown)}. "
                f"Hợp lệ: {', '.join(ALL_SCENES)}",
                file=sys.stderr,
            )
            raise SystemExit(2)

    check_endpoint(f"{args.backend.rstrip('/')}/workspace/config", "Backend FastAPI")
    check_endpoint(args.url, "Frontend Vite")

    with sync_playwright() as pw:
        browser, context = launch_clean_browser(
            pw,
            kiosk=args.kiosk,
            width=args.width,
            height=args.height,
            headless=args.headless,
        )
        page = context.new_page()
        page.goto(f"{args.url.rstrip('/')}/#overview", wait_until="networkidle")

        # Đảm bảo bắt đầu ở chế độ giao diện doanh nghiệp sạch (ẩn mã UC)
        page.evaluate("() => window.localStorage.setItem('skyveil.showUcBadges', 'false')")
        page.reload(wait_until="networkidle")

        if args.wait_enter and not args.headless:
            input(
                "Trình duyệt đã sẵn sàng. Bấm Start Recording trên OBS rồi nhấn Enter để bắt đầu..."
            )
        elif args.countdown > 0 and not args.headless:
            for sec in range(args.countdown, 0, -1):
                print(f"Bắt đầu demo sau {sec}s...", flush=True)
                time.sleep(1)

        runner = DemoRunner(
            page,
            base_url=args.url,
            mode=args.mode,
            pace=args.pace,
            timeout_s=args.timeout,
            run_campaign=args.run_campaign,
            standalone_check=args.standalone_check,
        )
        try:
            runner.run_scenes(scenes)
            runner.log("HOÀN TẤT toàn bộ kịch bản demo!")
            if not args.headless:
                runner.dwell(2.0)
        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    main()
