"""
Meds & Dialysis Management App
Mobile-first Flet + SQLite UI inspired by the reference phone design.

Features:
 1. Dashboard - everyday medication schedule (time, dose, stock, taken toggle),
    blood pressure chart, and everyday O2 level chart + circular O2 ring.
 2. Dialysis section - weights, water output, and per-session bill input in Taka (৳),
    with total bill summed up at the end of the page.
 3. Reports & Device Files section - attach files directly from device memory,
    input/filter/search medical reports, preview images, and open files.
"""

from datetime import date, datetime, timedelta
import os
import shutil
import subprocess
import sys
from typing import Dict, List, Optional
import flet as ft

from database import (
    init_db,
    add_daily_health,
    update_daily_health,
    toggle_med_taken,
    get_daily_health,
    delete_daily_health,
    get_health_summary,
    get_vitals_history,
    add_dialysis,
    update_dialysis,
    get_dialysis,
    get_dialysis_summary,
    delete_dialysis,
    add_report,
    update_report,
    get_reports,
    delete_report,
    get_patient_profile,
    save_patient_profile,
)


# ---------------------------------------------------------------------------
# Design tokens (matched to reference phone UI)
# ---------------------------------------------------------------------------
BG = "#F6F7FB"
OUTER_BG = "#E8EAF4"
SURFACE = "#FFFFFF"
BORDER_SUBTLE = "#ECEEF6"

PRIMARY = "#5E54F3"
PRIMARY_LIGHT = "#7E6BF8"
PRIMARY_SOFT = "#EEF0FF"

TEXT_DARK = "#181B2C"
TEXT_MUTED = "#727896"

SUCCESS = "#16A34A"
SUCCESS_SOFT = "#E7F8EE"
WARNING = "#E07A16"
WARNING_SOFT = "#FFF4E5"
DANGER = "#E13B5E"
DANGER_SOFT = "#FFEBEF"
INFO = "#2E7CF6"
INFO_SOFT = "#E9F3FF"

CURRENCY = "৳"
ATTACHMENTS_DIR = "attachments"
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}

CARD_SHADOW = ft.BoxShadow(
    spread_radius=0,
    blur_radius=14,
    color=ft.Colors.with_opacity(0.05, "#181B2C"),
    offset=ft.Offset(0, 4),
)

HERO_GRADIENT = ft.LinearGradient(
    begin=ft.Alignment.TOP_LEFT,
    end=ft.Alignment.BOTTOM_RIGHT,
    colors=[PRIMARY, PRIMARY_LIGHT],
)


def today_str() -> str:
    return date.today().isoformat()


def to_date_str(val) -> str:
    """Convert a date/datetime/str value to a local ISO YYYY-MM-DD string."""
    if val is None:
        return today_str()
    if isinstance(val, str):
        s = val.strip()
        if "T" in s and (s.endswith("Z") or "+" in s[10:] or "-" in s[10:]):
            try:
                dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
                return dt.astimezone().date().isoformat()
            except ValueError:
                pass
        return s[:10]
    if isinstance(val, datetime):
        if val.tzinfo is not None:
            return val.astimezone().date().isoformat()
        return val.date().isoformat()
    return val.isoformat()


def open_date_picker(page: ft.Page, current_iso: str, on_picked) -> None:
    """Open a Material DatePicker with safe datetime bounds and UTC-to-local conversion."""
    try:
        cur_dt = datetime.fromisoformat(to_date_str(current_iso))
    except ValueError:
        cur_dt = datetime.combine(date.today(), datetime.min.time())

    def on_change(ev):
        raw = getattr(ev.control, "value", None)
        if raw is None:
            raw = getattr(ev, "data", None)
        if raw is not None:
            on_picked(to_date_str(raw))

    dp = ft.DatePicker(
        first_date=datetime(2020, 1, 1),
        last_date=datetime(2035, 12, 31),
        value=cur_dt,
        on_change=on_change,
    )
    open_dialog(page, dp)


def greeting_text() -> str:
    hour = datetime.now().hour
    if hour < 12:
        return "Good Morning"
    if hour < 17:
        return "Good Afternoon"
    return "Good Evening"


def format_taka(amount: float) -> str:
    return f"{CURRENCY}{float(amount or 0):,.2f}"


def format_file_size(num_bytes: Optional[int]) -> str:
    if not num_bytes or num_bytes <= 0:
        return ""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.1f} MB"


def is_image_file(path_or_name: Optional[str]) -> bool:
    if not path_or_name:
        return False
    _, ext = os.path.splitext(path_or_name.lower())
    return ext in IMAGE_EXTENSIONS


def store_picked_file(picked_file, dest_dir: str = ATTACHMENTS_DIR) -> Dict:
    """Copy a picked device file into local app storage so it remains accessible."""
    os.makedirs(dest_dir, exist_ok=True)
    orig_name = os.path.basename(getattr(picked_file, "name", None) or "attachment")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    safe_name = f"{stamp}_{orig_name}"
    dest_path = os.path.abspath(os.path.join(dest_dir, safe_name))

    src_path = getattr(picked_file, "path", None)
    raw_bytes = getattr(picked_file, "bytes", None)
    size = getattr(picked_file, "size", None)

    if src_path and os.path.isfile(src_path):
        shutil.copy2(src_path, dest_path)
        size = size or os.path.getsize(dest_path)
    elif raw_bytes is not None:
        with open(dest_path, "wb") as f:
            f.write(raw_bytes)
        size = size or len(raw_bytes)
    else:
        dest_path = src_path or ""

    return {
        "file_name": orig_name,
        "file_path": dest_path,
        "file_size": int(size) if size is not None else None,
    }


def open_device_file(page: ft.Page, file_path: Optional[str]) -> None:
    """Open an attached file with the OS default viewer."""
    if not file_path or not os.path.exists(file_path):
        show_snack(page, "File not found on device", DANGER)
        return
    try:
        if sys.platform.startswith("win"):
            os.startfile(file_path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", file_path])
        else:
            subprocess.Popen(["xdg-open", file_path])
    except Exception as ex:
        show_snack(page, f"Could not open file: {ex}", DANGER)


def bp_status(sys_val: Optional[float], dia_val: Optional[float]) -> tuple:
    """Return (label, text_color, bg_color) for a blood pressure reading."""
    if not sys_val or not dia_val:
        return ("No Data", TEXT_MUTED, BG)
    if sys_val >= 140 or dia_val >= 90:
        return ("High", DANGER, DANGER_SOFT)
    if sys_val >= 120 or dia_val >= 80:
        return ("Elevated", WARNING, WARNING_SOFT)
    return ("Normal", SUCCESS, SUCCESS_SOFT)


def show_snack(page: ft.Page, message: str, bgcolor: str = TEXT_DARK) -> None:
    """Display a SnackBar using Flet 1.2+ dialog API with safe fallback."""
    sb = ft.SnackBar(
        content=ft.Text(message, color=ft.Colors.WHITE, size=13, weight=ft.FontWeight.W_500),
        bgcolor=bgcolor,
        behavior=ft.SnackBarBehavior.FLOATING,
        duration=2400,
    )
    if hasattr(page, "show_dialog"):
        page.show_dialog(sb)
    else:
        page.snack_bar = sb
        sb.open = True
        page.update()


def open_dialog(page: ft.Page, dlg: ft.DialogControl) -> None:
    """Open any DialogControl (AlertDialog, BottomSheet, DatePicker) safely."""
    if hasattr(page, "show_dialog"):
        if hasattr(page, "_dialogs") and dlg in page._dialogs.controls:
            return
        page.show_dialog(dlg)
    else:
        page.overlay.append(dlg)
        dlg.open = True
        page.update()


def close_dialog(page: ft.Page, dlg: Optional[ft.DialogControl] = None) -> None:
    """Close top dialog safely across Flet 1.2+ and test doubles."""
    if hasattr(page, "pop_dialog"):
        page.pop_dialog()
    elif dlg is not None:
        dlg.open = False
        page.update()


def styled_card(
    content: ft.Control,
    padding: int = 16,
    radius: int = 18,
    bgcolor: str = SURFACE,
    border_color: str = BORDER_SUBTLE,
    gradient: Optional[ft.LinearGradient] = None,
    on_click=None,
) -> ft.Container:
    return ft.Container(
        content=content,
        padding=padding,
        bgcolor=None if gradient else bgcolor,
        gradient=gradient,
        border_radius=radius,
        border=None if gradient else ft.Border.all(1, border_color),
        shadow=CARD_SHADOW,
        on_click=on_click,
    )


def pill_badge(text: str, fg: str, bg: str, size: int = 11) -> ft.Container:
    return ft.Container(
        content=ft.Text(text, size=size, weight=ft.FontWeight.W_600, color=fg),
        bgcolor=bg,
        padding=ft.Padding.symmetric(horizontal=9, vertical=4),
        border_radius=20,
    )


def icon_badge(icon, fg: str, bg: str, box_size: int = 42, icon_size: int = 20) -> ft.Container:
    return ft.Container(
        content=ft.Icon(icon, color=fg, size=icon_size),
        width=box_size,
        height=box_size,
        bgcolor=bg,
        border_radius=13,
        alignment=ft.Alignment.CENTER,
    )


def rounded_input(
    label: str,
    value: str = "",
    hint: str = "",
    input_filter: Optional[ft.InputFilter] = None,
    keyboard_type: Optional[ft.KeyboardType] = None,
    multiline: bool = False,
    min_lines: int = 1,
    read_only: bool = False,
    expand: bool | int | None = None,
    suffix_text: Optional[str] = None,
) -> ft.TextField:
    return ft.TextField(
        label=label,
        value=value,
        hint_text=hint,
        input_filter=input_filter,
        keyboard_type=keyboard_type,
        multiline=multiline,
        min_lines=min_lines,
        read_only=read_only,
        expand=expand,
        suffix=ft.Text(suffix_text, size=11, color=TEXT_MUTED) if suffix_text else None,
        text_size=13,
        dense=True,
        filled=True,
        fill_color=BG,
        border=ft.InputBorder.OUTLINE,
        content_padding=ft.Padding.symmetric(horizontal=12, vertical=10),
    )


def DECIMAL_FILTER() -> ft.InputFilter:
    return ft.InputFilter(regex_string=r"[0-9.]")


def INT_FILTER() -> ft.InputFilter:
    return ft.NumbersOnlyInputFilter()


# ===========================================================================
# DASHBOARD VIEW
# ===========================================================================
class DashboardView:
    """Phone-first Dashboard: day strip, hero summary, everyday BP/O2 charts, and meds list."""

    def __init__(self, page: ft.Page):
        self.page = page
        self.selected_date = today_str()

        self.greeting_txt = ft.Text(f"{greeting_text()} 👋", size=20, weight=ft.FontWeight.BOLD, color=TEXT_DARK)
        self.patient_sub_txt = ft.Text("Tap profile to add patient info", size=12, color=TEXT_MUTED)
        self.date_label_btn = ft.Text(self.selected_date, size=12, weight=ft.FontWeight.W_600, color=PRIMARY)
        self.day_strip_row = ft.Row(spacing=6, alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        self.hero_slot = ft.Container()
        self.kpi_row = ft.Row(spacing=8)
        self.bp_chart_slot = ft.Container()
        self.o2_chart_slot = ft.Container()
        self.records_col = ft.Column(spacing=10, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        self.med_count_badge = ft.Container()

    def build(self) -> ft.Control:
        self._populate()
        return ft.Column(
            [
                # Top greeting & patient profile header
                ft.Row(
                    [
                        ft.Container(
                            content=ft.Icon(ft.Icons.PERSON_ROUNDED, size=20, color=PRIMARY),
                            width=40,
                            height=40,
                            bgcolor=PRIMARY_SOFT,
                            border_radius=14,
                            alignment=ft.Alignment.CENTER,
                            tooltip="Edit patient info",
                            on_click=lambda _: self.open_patient_modal(),
                        ),
                        ft.Container(
                            content=ft.Column(
                                [self.greeting_txt, self.patient_sub_txt],
                                spacing=1,
                            ),
                            expand=True,
                            on_click=lambda _: self.open_patient_modal(),
                        ),
                        ft.Container(
                            content=ft.Row(
                                [
                                    ft.Icon(ft.Icons.CALENDAR_TODAY_ROUNDED, size=14, color=PRIMARY),
                                    self.date_label_btn,
                                ],
                                spacing=5,
                            ),
                            bgcolor=PRIMARY_SOFT,
                            padding=ft.Padding.symmetric(horizontal=10, vertical=7),
                            border_radius=12,
                            on_click=self._pick_date,
                        ),
                    ],
                    spacing=10,
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),

                # 5-day planner strip
                ft.Row(
                    [
                        ft.IconButton(
                            icon=ft.Icons.CHEVRON_LEFT_ROUNDED,
                            icon_size=20,
                            icon_color=TEXT_MUTED,
                            on_click=lambda _: self._shift_date(-5),
                            tooltip="Previous 5 days",
                        ),
                        ft.Container(content=self.day_strip_row, expand=True),
                        ft.IconButton(
                            icon=ft.Icons.CHEVRON_RIGHT_ROUNDED,
                            icon_size=20,
                            icon_color=TEXT_MUTED,
                            on_click=lambda _: self._shift_date(5),
                            tooltip="Next 5 days",
                        ),
                    ],
                    spacing=0,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),

                # Hero overview card
                self.hero_slot,

                # 3-card KPI row (BP, O2 Ring, Stock)
                self.kpi_row,

                # Everyday BP chart
                self.bp_chart_slot,

                # Everyday O2 chart
                self.o2_chart_slot,

                # Medications section header
                ft.Row(
                    [
                        ft.Row(
                            [
                                ft.Text("Medications & Log", size=16, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                                self.med_count_badge,
                            ],
                            spacing=8,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        ft.Container(
                            content=ft.Row(
                                [
                                    ft.Icon(ft.Icons.ADD_ROUNDED, size=15, color=ft.Colors.WHITE),
                                    ft.Text("Add", size=12, weight=ft.FontWeight.W_600, color=ft.Colors.WHITE),
                                ],
                                spacing=4,
                            ),
                            bgcolor=PRIMARY,
                            padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                            border_radius=20,
                            on_click=lambda _: self.open_entry_modal(),
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),

                # Medications list
                self.records_col,
                ft.Container(height=74),
            ],
            spacing=14,
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            expand=True,
        )

    def _populate(self) -> None:
        profile = get_patient_profile()
        p_name = (profile.get("name") or "").strip()
        self.greeting_txt.value = f"{greeting_text()}, {p_name} 👋" if p_name else f"{greeting_text()} 👋"

        meta_parts = []
        if profile.get("age"):
            meta_parts.append(f"Age {profile['age']}")
        if profile.get("blood_group"):
            meta_parts.append(profile["blood_group"])
        if profile.get("dry_weight") is not None:
            meta_parts.append(f"Dry Wt {profile['dry_weight']:.1f} kg")
        if profile.get("doctor_name"):
            meta_parts.append(f"Dr. {profile['doctor_name']}")
        self.patient_sub_txt.value = " • ".join(meta_parts) if meta_parts else "Tap profile icon to add patient info"

        self.date_label_btn.value = self.selected_date
        self._build_day_strip()

        records = get_daily_health(self.selected_date)
        summary = get_health_summary(self.selected_date)
        history = get_vitals_history(self.selected_date, days=7)

        self._build_hero_card(records, summary)
        self._build_kpis(records, summary)
        self.bp_chart_slot.content = self._build_bp_chart(history)
        self.o2_chart_slot.content = self._build_o2_chart(history)
        self._build_records_list(records)

    def refresh(self) -> None:
        self._populate()
        self.page.update()

    def _build_day_strip(self) -> None:
        sel = date.fromisoformat(self.selected_date)
        days = [sel + timedelta(days=offset) for offset in range(-2, 3)]
        pills = []
        for d in days:
            iso = d.isoformat()
            is_sel = iso == self.selected_date
            is_today = iso == today_str()
            pills.append(
                ft.Container(
                    content=ft.Column(
                        [
                            ft.Text(
                                d.strftime("%a").upper()[:3],
                                size=10,
                                weight=ft.FontWeight.W_600,
                                color=ft.Colors.with_opacity(0.85, ft.Colors.WHITE) if is_sel else TEXT_MUTED,
                            ),
                            ft.Text(
                                str(d.day),
                                size=15,
                                weight=ft.FontWeight.BOLD,
                                color=ft.Colors.WHITE if is_sel else (PRIMARY if is_today else TEXT_DARK),
                            ),
                        ],
                        spacing=2,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    expand=True,
                    padding=ft.Padding.symmetric(vertical=9),
                    bgcolor=PRIMARY if is_sel else SURFACE,
                    border_radius=14,
                    border=None if is_sel else ft.Border.all(1, PRIMARY if is_today else BORDER_SUBTLE),
                    animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
                    shadow=ft.BoxShadow(
                        blur_radius=10,
                        color=ft.Colors.with_opacity(0.28, PRIMARY),
                        offset=ft.Offset(0, 4),
                    ) if is_sel else None,
                    on_click=lambda _, target=iso: self._select_date(target),
                )
            )
        self.day_strip_row.controls = pills

    def _build_hero_card(self, records: List[Dict], summary: Dict) -> None:
        med_rows = [r for r in records if r["medication"] != "Vitals Check"]
        total_meds = len(med_rows)
        taken_meds = sum(1 for r in med_rows if r.get("taken"))
        progress = (taken_meds / total_meds) if total_meds > 0 else 0.0

        avg_sys = summary.get("avg_bp_sys")
        avg_dia = summary.get("avg_bp_dia")
        avg_o2 = summary.get("avg_o2")
        bp_txt = f"{round(avg_sys)}/{round(avg_dia)}" if avg_sys and avg_dia else "--/--"
        o2_txt = f"{round(avg_o2)}%" if avg_o2 else "--%"
        stock_txt = str(summary.get("total_stock") or 0)

        headline = (
            f"{taken_meds} of {total_meds} Meds Taken"
            if total_meds > 0
            else "No Meds Scheduled"
        )
        subline = (
            f"{round(progress * 100)}% Completed for {self.selected_date}"
            if total_meds > 0
            else f"Tap + to add meds or vitals for {self.selected_date}"
        )

        self.hero_slot.content = styled_card(
            ft.Column(
                [
                    ft.Row(
                        [
                            ft.Column(
                                [
                                    ft.Container(
                                        content=ft.Text(
                                            "TODAY'S CARE PLAN" if self.selected_date == today_str() else self.selected_date,
                                            size=10,
                                            weight=ft.FontWeight.W_600,
                                            color=ft.Colors.WHITE,
                                        ),
                                        bgcolor=ft.Colors.with_opacity(0.2, ft.Colors.WHITE),
                                        padding=ft.Padding.symmetric(horizontal=8, vertical=3),
                                        border_radius=10,
                                    ),
                                    ft.Text(headline, size=18, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                                    ft.Text(subline, size=11, color=ft.Colors.with_opacity(0.85, ft.Colors.WHITE)),
                                ],
                                spacing=4,
                                expand=True,
                            ),
                            ft.Container(
                                content=ft.Icon(ft.Icons.ADD_ROUNDED, color=PRIMARY, size=24),
                                width=42,
                                height=42,
                                bgcolor=ft.Colors.WHITE,
                                border_radius=21,
                                alignment=ft.Alignment.CENTER,
                                on_click=lambda _: self.open_entry_modal(),
                                tooltip="Add medication or vitals",
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.ProgressBar(
                        value=progress,
                        bar_height=7,
                        color=ft.Colors.WHITE,
                        bgcolor=ft.Colors.with_opacity(0.25, ft.Colors.WHITE),
                        border_radius=6,
                    ),
                    ft.Row(
                        [
                            self._hero_stat_pill(ft.Icons.MEDICATION_ROUNDED, f"Stock: {stock_txt}"),
                            self._hero_stat_pill(ft.Icons.MONITOR_HEART_ROUNDED, f"BP: {bp_txt}"),
                            self._hero_stat_pill(ft.Icons.AIR_ROUNDED, f"O2: {o2_txt}"),
                        ],
                        spacing=8,
                        wrap=True,
                    ),
                ],
                spacing=12,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
            padding=18,
            radius=20,
            gradient=HERO_GRADIENT,
        )

    def _hero_stat_pill(self, icon, label: str) -> ft.Container:
        return ft.Container(
            content=ft.Row(
                [
                    ft.Icon(icon, size=13, color=ft.Colors.WHITE),
                    ft.Text(label, size=11, weight=ft.FontWeight.W_600, color=ft.Colors.WHITE),
                ],
                spacing=4,
                tight=True,
            ),
            bgcolor=ft.Colors.with_opacity(0.18, ft.Colors.WHITE),
            padding=ft.Padding.symmetric(horizontal=9, vertical=5),
            border_radius=12,
        )

    def _build_kpis(self, records: List[Dict], summary: Dict) -> None:
        avg_sys = summary.get("avg_bp_sys")
        avg_dia = summary.get("avg_bp_dia")
        avg_o2 = summary.get("avg_o2")
        total_stock = int(summary.get("total_stock") or 0)
        low_stock = int(summary.get("low_stock_count") or 0)

        bp_val = f"{round(avg_sys)}/{round(avg_dia)}" if avg_sys and avg_dia else "--/--"
        bp_label, bp_fg, bp_bg = bp_status(avg_sys, avg_dia)

        o2_val_num = float(avg_o2) if avg_o2 else 0.0
        o2_label = f"{round(o2_val_num)}%" if avg_o2 else "--%"
        o2_color = SUCCESS if o2_val_num >= 95 else (WARNING if o2_val_num >= 90 else DANGER)
        if not avg_o2:
            o2_color = PRIMARY

        bp_card = styled_card(
            ft.Column(
                [
                    ft.Text("Blood Pressure", size=11, color=TEXT_MUTED, weight=ft.FontWeight.W_500),
                    ft.Text(bp_val, size=18, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                    pill_badge(bp_label, bp_fg, bp_bg, size=10),
                ],
                spacing=6,
                horizontal_alignment=ft.CrossAxisAlignment.START,
            ),
            padding=12,
            radius=16,
            on_click=lambda _: self.open_entry_modal(vitals_focus=True),
        )
        bp_card.expand = True

        o2_card = styled_card(
            ft.Column(
                [
                    ft.Text("O2 Level", size=11, color=TEXT_MUTED, weight=ft.FontWeight.W_500),
                    ft.Stack(
                        [
                            ft.ProgressRing(
                                value=min(max(o2_val_num / 100.0, 0.0), 1.0) if avg_o2 else 0.0,
                                width=46,
                                height=46,
                                stroke_width=5,
                                color=o2_color,
                                bgcolor=SUCCESS_SOFT if o2_val_num >= 95 else PRIMARY_SOFT,
                            ),
                            ft.Container(
                                content=ft.Text(o2_label, size=11, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                                width=46,
                                height=46,
                                alignment=ft.Alignment.CENTER,
                            ),
                        ],
                        width=46,
                        height=46,
                    ),
                ],
                spacing=6,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=12,
            radius=16,
            on_click=lambda _: self.open_entry_modal(vitals_focus=True),
        )
        o2_card.expand = True

        stock_badge = (
            pill_badge(f"{low_stock} Low", WARNING, WARNING_SOFT, size=10)
            if low_stock > 0
            else pill_badge("In Stock", PRIMARY, PRIMARY_SOFT, size=10)
        )
        stock_card = styled_card(
            ft.Column(
                [
                    ft.Text("Med Stock", size=11, color=TEXT_MUTED, weight=ft.FontWeight.W_500),
                    ft.Text(str(total_stock), size=18, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                    stock_badge,
                ],
                spacing=6,
                horizontal_alignment=ft.CrossAxisAlignment.START,
            ),
            padding=12,
            radius=16,
        )
        stock_card.expand = True

        self.kpi_row.controls = [bp_card, o2_card, stock_card]

    def _build_bp_chart(self, history: List[Dict]) -> ft.Control:
        has_any = any(h["avg_bp_sys"] is not None for h in history)
        header = ft.Row(
            [
                ft.Column(
                    [
                        ft.Text("Pressure Chart", size=15, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                        ft.Text("Everyday Sys / Dia (last 7 days)", size=11, color=TEXT_MUTED),
                    ],
                    spacing=1,
                    expand=True,
                ),
                ft.Container(
                    content=ft.Text("+ Log BP/O2", size=11, weight=ft.FontWeight.W_600, color=PRIMARY),
                    bgcolor=PRIMARY_SOFT,
                    padding=ft.Padding.symmetric(horizontal=10, vertical=5),
                    border_radius=12,
                    on_click=lambda _: self.open_entry_modal(vitals_focus=True),
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        if not has_any:
            return styled_card(
                ft.Column(
                    [
                        header,
                        ft.Container(
                            content=ft.Text(
                                "No blood pressure logged yet. Tap '+ Log BP/O2' to start your daily chart.",
                                size=12,
                                color=TEXT_MUTED,
                                text_align=ft.TextAlign.CENTER,
                            ),
                            height=110,
                            alignment=ft.Alignment.CENTER,
                        ),
                    ],
                    spacing=8,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                ),
                padding=14,
            )

        max_sys = max((h["avg_bp_sys"] or 0) for h in history)
        scale_max = max(160.0, max_sys + 15.0)
        bar_max_h = 84

        cols = []
        for h in history:
            sys_v = h["avg_bp_sys"]
            dia_v = h["avg_bp_dia"]
            d_obj = date.fromisoformat(h["entry_date"])
            is_sel = h["entry_date"] == self.selected_date

            sys_h = max(6, int((sys_v / scale_max) * bar_max_h)) if sys_v else 0
            dia_h = max(6, int((dia_v / scale_max) * bar_max_h)) if dia_v else 0
            val_lbl = f"{round(sys_v)}/{round(dia_v)}" if sys_v and dia_v else "-"

            bars = ft.Row(
                [
                    ft.Container(
                        width=10,
                        height=bar_max_h,
                        bgcolor=BG,
                        border_radius=6,
                        alignment=ft.Alignment.BOTTOM_CENTER,
                        content=ft.Container(
                            width=10,
                            height=sys_h,
                            bgcolor=PRIMARY if sys_v else ft.Colors.TRANSPARENT,
                            border_radius=6,
                        ),
                    ),
                    ft.Container(
                        width=10,
                        height=bar_max_h,
                        bgcolor=BG,
                        border_radius=6,
                        alignment=ft.Alignment.BOTTOM_CENTER,
                        content=ft.Container(
                            width=10,
                            height=dia_h,
                            bgcolor="#A59DFC" if dia_v else ft.Colors.TRANSPARENT,
                            border_radius=6,
                        ),
                    ),
                ],
                spacing=3,
                alignment=ft.MainAxisAlignment.CENTER,
            )

            cols.append(
                ft.Column(
                    [
                        ft.Text(val_lbl, size=9, weight=ft.FontWeight.W_600, color=TEXT_DARK if sys_v else TEXT_MUTED),
                        bars,
                        ft.Text(
                            d_obj.strftime("%d"),
                            size=10,
                            weight=ft.FontWeight.BOLD if is_sel else ft.FontWeight.W_500,
                            color=PRIMARY if is_sel else TEXT_MUTED,
                        ),
                    ],
                    spacing=4,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    expand=True,
                )
            )

        legend = ft.Row(
            [
                ft.Row([ft.Container(width=8, height=8, bgcolor=PRIMARY, border_radius=4), ft.Text("Systolic", size=10, color=TEXT_MUTED)], spacing=4),
                ft.Row([ft.Container(width=8, height=8, bgcolor="#A59DFC", border_radius=4), ft.Text("Diastolic", size=10, color=TEXT_MUTED)], spacing=4),
            ],
            spacing=14,
            alignment=ft.MainAxisAlignment.CENTER,
        )

        return styled_card(
            ft.Column([header, ft.Row(cols, spacing=4), legend], spacing=10, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
            padding=14,
        )

    def _build_o2_chart(self, history: List[Dict]) -> ft.Control:
        has_any = any(h["avg_o2"] is not None for h in history)
        header = ft.Row(
            [
                ft.Column(
                    [
                        ft.Text("O2 Level (SpO2)", size=15, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                        ft.Text("Everyday oxygen saturation (last 7 days)", size=11, color=TEXT_MUTED),
                    ],
                    spacing=1,
                    expand=True,
                ),
                pill_badge("Target >=95%", SUCCESS, SUCCESS_SOFT, size=10),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        if not has_any:
            return styled_card(
                ft.Column(
                    [
                        header,
                        ft.Container(
                            content=ft.Text(
                                "No O2 readings logged yet. Add a daily O2 % reading to track trends.",
                                size=12,
                                color=TEXT_MUTED,
                                text_align=ft.TextAlign.CENTER,
                            ),
                            height=96,
                            alignment=ft.Alignment.CENTER,
                        ),
                    ],
                    spacing=8,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                ),
                padding=14,
            )

        bar_max_h = 78
        cols = []
        for h in history:
            o2 = h["avg_o2"]
            d_obj = date.fromisoformat(h["entry_date"])
            is_sel = h["entry_date"] == self.selected_date

            if o2 is not None:
                norm = max(0.0, min(1.0, (float(o2) - 75.0) / 25.0))
                bar_h = max(10, int(norm * bar_max_h))
                bar_color = SUCCESS if o2 >= 95 else (WARNING if o2 >= 90 else DANGER)
                lbl = f"{round(o2)}%"
            else:
                bar_h = 0
                bar_color = ft.Colors.TRANSPARENT
                lbl = "-"

            cols.append(
                ft.Column(
                    [
                        ft.Text(lbl, size=9, weight=ft.FontWeight.W_600, color=TEXT_DARK if o2 else TEXT_MUTED),
                        ft.Container(
                            width=18,
                            height=bar_max_h,
                            bgcolor=SUCCESS_SOFT if o2 is None or o2 >= 95 else WARNING_SOFT,
                            border_radius=8,
                            alignment=ft.Alignment.BOTTOM_CENTER,
                            content=ft.Container(
                                width=18,
                                height=bar_h,
                                bgcolor=bar_color,
                                border_radius=8,
                            ),
                        ),
                        ft.Text(
                            d_obj.strftime("%d"),
                            size=10,
                            weight=ft.FontWeight.BOLD if is_sel else ft.FontWeight.W_500,
                            color=PRIMARY if is_sel else TEXT_MUTED,
                        ),
                    ],
                    spacing=4,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    expand=True,
                )
            )

        return styled_card(
            ft.Column([header, ft.Row(cols, spacing=4)], spacing=10, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
            padding=14,
        )

    def _build_records_list(self, records: List[Dict]) -> None:
        self.med_count_badge.content = pill_badge(str(len(records)), PRIMARY, PRIMARY_SOFT, size=11)
        if not records:
            self.records_col.controls = [
                styled_card(
                    ft.Column(
                        [
                            ft.Icon(ft.Icons.MEDICATION_OUTLINED, size=32, color=PRIMARY_LIGHT),
                            ft.Text("No medications or vitals for this day", size=13, weight=ft.FontWeight.W_600, color=TEXT_DARK),
                            ft.Text("Tap 'Add' above or the + button to log meds, stock, BP, and O2.", size=11, color=TEXT_MUTED, text_align=ft.TextAlign.CENTER),
                        ],
                        spacing=6,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    padding=20,
                )
            ]
            return

        cards = []
        for r in records:
            is_vitals_only = r["medication"] == "Vitals Check"
            is_taken = bool(r.get("taken"))
            stock_val = int(r.get("stock") or 0)

            if is_vitals_only:
                badge = icon_badge(ft.Icons.MONITOR_HEART_ROUNDED, INFO, INFO_SOFT)
            elif is_taken:
                badge = icon_badge(ft.Icons.CHECK_CIRCLE_ROUNDED, SUCCESS, SUCCESS_SOFT)
            else:
                badge = icon_badge(ft.Icons.MEDICATION_ROUNDED, PRIMARY, PRIMARY_SOFT)

            vitals_bits = []
            if r.get("bp_sys") and r.get("bp_dia"):
                vitals_bits.append(f"BP {r['bp_sys']}/{r['bp_dia']}")
            if r.get("o2_level"):
                vitals_bits.append(f"O2 {r['o2_level']}%")
            vitals_line = " • ".join(vitals_bits)

            sub_bits = [r["med_time"]]
            if not is_vitals_only:
                sub_bits.append(r["dose"])
            if vitals_line:
                sub_bits.append(vitals_line)

            stock_pill = None
            if not is_vitals_only:
                if stock_val <= 5:
                    stock_pill = pill_badge(f"Low: {stock_val}", DANGER if stock_val == 0 else WARNING, DANGER_SOFT if stock_val == 0 else WARNING_SOFT, size=10)
                else:
                    stock_pill = pill_badge(f"Stock: {stock_val}", PRIMARY, PRIMARY_SOFT, size=10)

            actions = []
            if not is_vitals_only:
                actions.append(
                    ft.Container(
                        content=ft.Icon(
                            ft.Icons.CHECK_ROUNDED if is_taken else ft.Icons.CIRCLE_OUTLINED,
                            size=18,
                            color=ft.Colors.WHITE if is_taken else PRIMARY,
                        ),
                        width=32,
                        height=32,
                        bgcolor=SUCCESS if is_taken else PRIMARY_SOFT,
                        border_radius=10,
                        alignment=ft.Alignment.CENTER,
                        tooltip="Mark Taken (updates stock)" if not is_taken else "Undo Taken",
                        on_click=lambda _, rid=r["id"]: self._toggle_taken(rid),
                    )
                )
            actions.append(
                ft.IconButton(
                    icon=ft.Icons.EDIT_OUTLINED,
                    icon_size=18,
                    icon_color=TEXT_MUTED,
                    tooltip="Edit",
                    on_click=lambda _, rec=r: self.open_entry_modal(record=rec),
                )
            )
            actions.append(
                ft.IconButton(
                    icon=ft.Icons.DELETE_OUTLINE_ROUNDED,
                    icon_size=18,
                    icon_color=DANGER,
                    tooltip="Delete",
                    on_click=lambda _, rid=r["id"]: self._delete_record(rid),
                )
            )

            info_col = ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text(
                                r["medication"],
                                size=14,
                                weight=ft.FontWeight.BOLD,
                                color=TEXT_MUTED if is_taken else TEXT_DARK,
                                expand=True,
                            ),
                            *([stock_pill] if stock_pill else []),
                        ],
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Text(" • ".join(sub_bits), size=11, color=TEXT_MUTED),
                ],
                spacing=4,
                expand=True,
            )

            cards.append(
                styled_card(
                    ft.Row(
                        [badge, info_col, ft.Row(actions, spacing=0, tight=True)],
                        spacing=10,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    padding=12,
                    radius=16,
                )
            )
        self.records_col.controls = cards

    def _select_date(self, iso_date: str) -> None:
        self.selected_date = iso_date
        self.refresh()

    def _shift_date(self, delta_days: int) -> None:
        d = date.fromisoformat(self.selected_date) + timedelta(days=delta_days)
        self.selected_date = d.isoformat()
        self.refresh()

    def _pick_date(self, e) -> None:
        open_date_picker(self.page, self.selected_date, self._select_date)

    def open_patient_modal(self) -> None:
        """Open BottomSheet to enter/update patient name and clinical profile details."""
        prof = get_patient_profile()
        name_tf = rounded_input("Patient Name", value=prof.get("name") or "", hint="e.g. Rahim Uddin")
        age_tf = rounded_input("Age", value=prof.get("age") or "", hint="45", input_filter=INT_FILTER(), keyboard_type=ft.KeyboardType.NUMBER, expand=True)
        blood_tf = rounded_input("Blood Group", value=prof.get("blood_group") or "", hint="O+", expand=True)
        dry_wt_tf = rounded_input(
            "Dry Weight (kg)",
            value=str(prof["dry_weight"]) if prof.get("dry_weight") is not None else "",
            hint="68.0",
            input_filter=DECIMAL_FILTER(),
            keyboard_type=ft.KeyboardType.NUMBER,
            expand=True,
        )
        doc_tf = rounded_input("Doctor Name", value=prof.get("doctor_name") or "", hint="Dr. Rahman", expand=True)
        notes_tf = rounded_input(
            "Allergies / Medical Notes",
            value=prof.get("notes") or "",
            hint="Dialysis schedule, allergies, emergency contact...",
            multiline=True,
            min_lines=2,
        )

        sheet_ref: Dict[str, Optional[ft.BottomSheet]] = {"sheet": None}

        def save_patient(_):
            dw_raw = (dry_wt_tf.value or "").strip()
            try:
                dw = float(dw_raw) if dw_raw else None
            except ValueError:
                show_snack(self.page, "Enter a valid dry weight number", DANGER)
                return

            save_patient_profile(
                name=name_tf.value or "",
                age=age_tf.value or "",
                blood_group=blood_tf.value or "",
                dry_weight=dw,
                doctor_name=doc_tf.value or "",
                notes=notes_tf.value or "",
            )
            close_dialog(self.page, sheet_ref["sheet"])
            self.refresh()
            show_snack(self.page, "Patient info saved!", SUCCESS)

        sheet = ft.BottomSheet(
            show_drag_handle=True,
            scrollable=True,
            bgcolor=SURFACE,
            content=ft.Container(
                padding=ft.Padding.only(left=18, right=18, bottom=22, top=4),
                content=ft.Column(
                    [
                        ft.Text("Patient Information", size=17, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                        ft.Text("Displayed on your daily health dashboard", size=12, color=TEXT_MUTED),
                        name_tf,
                        ft.Row([age_tf, blood_tf], spacing=10),
                        ft.Row([dry_wt_tf, doc_tf], spacing=10),
                        notes_tf,
                        ft.FilledButton(
                            content="Save Patient Info",
                            icon=ft.Icons.CHECK_ROUNDED,
                            on_click=save_patient,
                            style=ft.ButtonStyle(
                                bgcolor=PRIMARY,
                                color=ft.Colors.WHITE,
                                shape=ft.RoundedRectangleBorder(radius=14),
                                padding=ft.Padding.symmetric(vertical=14),
                            ),
                        ),
                    ],
                    spacing=10,
                    tight=True,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                ),
            ),
        )
        sheet_ref["sheet"] = sheet
        open_dialog(self.page, sheet)

    def _toggle_taken(self, record_id: int) -> None:
        updated = toggle_med_taken(record_id)
        self.refresh()
        if updated:
            msg = (
                f"Marked {updated['medication']} taken (Stock: {updated['stock']})"
                if updated["taken"]
                else f"Unmarked {updated['medication']} (Stock: {updated['stock']})"
            )
            show_snack(self.page, msg, SUCCESS if updated["taken"] else TEXT_DARK)

    def _delete_record(self, record_id: int) -> None:
        delete_daily_health(record_id)
        self.refresh()
        show_snack(self.page, "Entry deleted", TEXT_DARK)

    def open_entry_modal(self, record: Optional[Dict] = None, vitals_focus: bool = False) -> None:
        """Open a mobile-friendly BottomSheet to add or edit medication & vitals."""
        is_edit = record is not None
        med_time_tf = rounded_input("Time", value=record["med_time"] if is_edit else "08:00 AM", expand=True)
        med_name_tf = rounded_input(
            "Medication Name",
            value="" if not is_edit else ("" if record["medication"] == "Vitals Check" else record["medication"]),
            hint="e.g. Metformin (optional if only logging BP/O2)",
        )
        dose_tf = rounded_input("Dose", value=record["dose"] if is_edit and record["dose"] != "-" else "", hint="500mg", expand=True)
        stock_tf = rounded_input(
            "Stock (pills)",
            value=str(record["stock"]) if is_edit else "0",
            input_filter=INT_FILTER(),
            keyboard_type=ft.KeyboardType.NUMBER,
            expand=True,
        )
        bp_sys_tf = rounded_input(
            "BP Sys",
            value=str(record["bp_sys"]) if is_edit and record.get("bp_sys") else "",
            hint="120",
            input_filter=INT_FILTER(),
            keyboard_type=ft.KeyboardType.NUMBER,
            expand=True,
        )
        bp_dia_tf = rounded_input(
            "BP Dia",
            value=str(record["bp_dia"]) if is_edit and record.get("bp_dia") else "",
            hint="80",
            input_filter=INT_FILTER(),
            keyboard_type=ft.KeyboardType.NUMBER,
            expand=True,
        )
        o2_tf = rounded_input(
            "O2 %",
            value=str(record["o2_level"]) if is_edit and record.get("o2_level") else "",
            hint="98",
            input_filter=INT_FILTER(),
            keyboard_type=ft.KeyboardType.NUMBER,
            expand=True,
        )

        def set_preset(val: str):
            med_time_tf.value = val
            self.page.update()

        preset_row = ft.Row(
            [pill_badge(t, PRIMARY, PRIMARY_SOFT, size=10) for t in ("08:00 AM", "01:00 PM", "08:00 PM")],
            spacing=6,
        )
        for chip, t in zip(preset_row.controls, ("08:00 AM", "01:00 PM", "08:00 PM")):
            chip.on_click = lambda _, val=t: set_preset(val)

        sheet_ref: Dict[str, Optional[ft.BottomSheet]] = {"sheet": None}

        def save_clicked(_):
            time_val = (med_time_tf.value or "").strip() or "08:00 AM"
            med_val = (med_name_tf.value or "").strip()
            dose_val = (dose_tf.value or "").strip()
            stock_val = int(stock_tf.value) if (stock_tf.value or "").strip() else 0
            sys_val = int(bp_sys_tf.value) if (bp_sys_tf.value or "").strip() else None
            dia_val = int(bp_dia_tf.value) if (bp_dia_tf.value or "").strip() else None
            o2_val = int(o2_tf.value) if (o2_tf.value or "").strip() else None

            if not med_val and sys_val is None and dia_val is None and o2_val is None:
                show_snack(self.page, "Enter a medication or BP / O2 reading", DANGER)
                return

            if (sys_val is not None) != (dia_val is not None):
                show_snack(self.page, "Enter both BP Systolic and Diastolic", DANGER)
                return

            if o2_val is not None and not (50 <= o2_val <= 100):
                show_snack(self.page, "O2 level must be between 50 and 100%", DANGER)
                return

            if not med_val:
                med_val = "Vitals Check"
                dose_val = "-"
            elif not dose_val:
                dose_val = "1 dose"

            if is_edit:
                update_daily_health(
                    record["id"], self.selected_date, time_val, med_val, dose_val,
                    stock_val, sys_val, dia_val, o2_val,
                )
            else:
                add_daily_health(
                    self.selected_date, time_val, med_val, dose_val,
                    stock_val, sys_val, dia_val, o2_val,
                )

            close_dialog(self.page, sheet_ref["sheet"])
            self.refresh()
            show_snack(self.page, "Updated!" if is_edit else "Saved!", SUCCESS)

        title = "Edit Entry" if is_edit else ("Log Vitals (BP & O2)" if vitals_focus else "Add Medication & Vitals")
        sheet = ft.BottomSheet(
            show_drag_handle=True,
            scrollable=True,
            bgcolor=SURFACE,
            content=ft.Container(
                padding=ft.Padding.only(left=18, right=18, bottom=22, top=4),
                content=ft.Column(
                    [
                        ft.Text(title, size=17, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                        ft.Text(f"Date: {self.selected_date}", size=12, color=TEXT_MUTED),
                        ft.Row([med_time_tf], spacing=8),
                        preset_row,
                        med_name_tf,
                        ft.Row([dose_tf, stock_tf], spacing=10),
                        ft.Text("Daily Vitals (Optional)", size=12, weight=ft.FontWeight.W_600, color=TEXT_MUTED),
                        ft.Row([bp_sys_tf, bp_dia_tf, o2_tf], spacing=8),
                        ft.FilledButton(
                            content="Update Entry" if is_edit else "Save Entry",
                            icon=ft.Icons.CHECK_ROUNDED,
                            on_click=save_clicked,
                            style=ft.ButtonStyle(
                                bgcolor=PRIMARY,
                                color=ft.Colors.WHITE,
                                shape=ft.RoundedRectangleBorder(radius=14),
                                padding=ft.Padding.symmetric(vertical=14),
                            ),
                        ),
                    ],
                    spacing=10,
                    tight=True,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                ),
            ),
        )
        sheet_ref["sheet"] = sheet
        open_dialog(self.page, sheet)


# ===========================================================================
# DIALYSIS VIEW
# ===========================================================================
class DialysisView:
    """Phone-first Dialysis section: weights, water output, Taka bill input + total at page end."""

    def __init__(self, page: ft.Page):
        self.page = page
        self.selected_date = today_str()

        self.date_btn_txt = ft.Text(self.selected_date, size=13, weight=ft.FontWeight.W_600, color=PRIMARY)
        self.weight_tf = rounded_input(
            "Weight (kg)",
            hint="70.5",
            input_filter=DECIMAL_FILTER(),
            keyboard_type=ft.KeyboardType.NUMBER,
            expand=True,
        )
        self.water_tf = rounded_input(
            "Water Out (L)",
            hint="2.4",
            input_filter=DECIMAL_FILTER(),
            keyboard_type=ft.KeyboardType.NUMBER,
            expand=True,
        )
        self.bill_tf = rounded_input(
            f"Bill ({CURRENCY})",
            hint="3500",
            input_filter=DECIMAL_FILTER(),
            keyboard_type=ft.KeyboardType.NUMBER,
            expand=2,
        )
        self.notes_tf = rounded_input(
            "Notes (optional)",
            hint="Session notes",
            expand=3,
        )

        self.kpi_row = ft.Row(spacing=8)
        self.sessions_col = ft.Column(spacing=10, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        self.total_bill_slot = ft.Container()

    def build(self) -> ft.Control:
        self._populate()
        return ft.Column(
            [
                # Header
                ft.Row(
                    [
                        ft.Column(
                            [
                                ft.Text("Dialysis", size=22, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                                ft.Text("Weights, water output & session bills (Taka)", size=12, color=TEXT_MUTED),
                            ],
                            spacing=1,
                            expand=True,
                        ),
                        icon_badge(ft.Icons.WATER_DROP_ROUNDED, INFO, INFO_SOFT),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),

                # KPI strip
                self.kpi_row,

                # Add session card
                styled_card(
                    ft.Column(
                        [
                            ft.Row(
                                [
                                    ft.Text("Log Dialysis Session", size=15, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                                    ft.Container(
                                        content=ft.Row(
                                            [
                                                ft.Icon(ft.Icons.CALENDAR_TODAY_ROUNDED, size=13, color=PRIMARY),
                                                self.date_btn_txt,
                                            ],
                                            spacing=5,
                                        ),
                                        bgcolor=PRIMARY_SOFT,
                                        padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                                        border_radius=10,
                                        on_click=self._pick_date,
                                    ),
                                ],
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                            ft.Row([self.weight_tf, self.water_tf], spacing=10),
                            ft.Row([self.bill_tf, self.notes_tf], spacing=10),
                            ft.FilledButton(
                                content="Save Session",
                                icon=ft.Icons.ADD_CIRCLE_OUTLINE_ROUNDED,
                                on_click=self._save_session,
                                style=ft.ButtonStyle(
                                    bgcolor=PRIMARY,
                                    color=ft.Colors.WHITE,
                                    shape=ft.RoundedRectangleBorder(radius=14),
                                    padding=ft.Padding.symmetric(vertical=13),
                                ),
                            ),
                        ],
                        spacing=10,
                        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                    ),
                    padding=15,
                ),

                # Recorded sessions
                ft.Text("Recorded Sessions", size=16, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                self.sessions_col,

                # Total bill added up at the end of the page
                self.total_bill_slot,
                ft.Container(height=74),
            ],
            spacing=14,
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            expand=True,
        )

    def _populate(self) -> None:
        self.date_btn_txt.value = self.selected_date
        sessions = get_dialysis()
        summary = get_dialysis_summary()

        count = int(summary.get("session_count") or 0)
        avg_w = summary.get("avg_weight")
        total_water = float(summary.get("total_water_output") or 0.0)
        total_bill = float(summary.get("total_bill") or 0.0)

        c1 = styled_card(
            ft.Column(
                [
                    ft.Text("Sessions", size=11, color=TEXT_MUTED),
                    ft.Text(str(count), size=18, weight=ft.FontWeight.BOLD, color=PRIMARY),
                ],
                spacing=4,
            ),
            padding=12,
            radius=16,
        )
        c1.expand = True

        c2 = styled_card(
            ft.Column(
                [
                    ft.Text("Avg Weight", size=11, color=TEXT_MUTED),
                    ft.Text(f"{avg_w:.1f} kg" if avg_w else "--", size=18, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                ],
                spacing=4,
            ),
            padding=12,
            radius=16,
        )
        c2.expand = True

        c3 = styled_card(
            ft.Column(
                [
                    ft.Text("Water Out", size=11, color=TEXT_MUTED),
                    ft.Text(f"{total_water:.1f} L", size=18, weight=ft.FontWeight.BOLD, color=INFO),
                ],
                spacing=4,
            ),
            padding=12,
            radius=16,
        )
        c3.expand = True

        self.kpi_row.controls = [c1, c2, c3]

        if not sessions:
            self.sessions_col.controls = [
                styled_card(
                    ft.Column(
                        [
                            ft.Icon(ft.Icons.WATER_DROP_OUTLINED, size=30, color=INFO),
                            ft.Text("No dialysis sessions yet", size=13, weight=ft.FontWeight.W_600, color=TEXT_DARK),
                            ft.Text("Log weight, water output, and bill above.", size=11, color=TEXT_MUTED),
                        ],
                        spacing=5,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    padding=20,
                )
            ]
        else:
            cards = []
            for r in sessions:
                w_txt = f"{r['weight']:.1f} kg" if r.get("weight") is not None else "-"
                water_txt = f"{r['water_output']:.2f} L" if r.get("water_output") is not None else "-"
                bill_txt = format_taka(r.get("bill_amount") or 0)
                note_txt = (r.get("notes") or "").strip()

                cards.append(
                    styled_card(
                        ft.Row(
                            [
                                icon_badge(ft.Icons.WATER_DROP_ROUNDED, INFO, INFO_SOFT),
                                ft.Column(
                                    [
                                        ft.Row(
                                            [
                                                ft.Text(r["entry_date"], size=13, weight=ft.FontWeight.BOLD, color=TEXT_DARK, expand=True),
                                                pill_badge(bill_txt, PRIMARY, PRIMARY_SOFT, size=11),
                                            ],
                                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                        ),
                                        ft.Text(f"Weight: {w_txt}  •  Water Out: {water_txt}", size=11, color=TEXT_MUTED),
                                        *([ft.Text(note_txt, size=11, color=TEXT_DARK, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)] if note_txt else []),
                                    ],
                                    spacing=3,
                                    expand=True,
                                ),
                                ft.Row(
                                    [
                                        ft.IconButton(
                                            icon=ft.Icons.EDIT_OUTLINED,
                                            icon_size=18,
                                            icon_color=TEXT_MUTED,
                                            tooltip="Edit",
                                            on_click=lambda _, rec=r: self.open_edit_modal(rec),
                                        ),
                                        ft.IconButton(
                                            icon=ft.Icons.DELETE_OUTLINE_ROUNDED,
                                            icon_size=18,
                                            icon_color=DANGER,
                                            tooltip="Delete",
                                            on_click=lambda _, rid=r["id"]: self._delete_session(rid),
                                        ),
                                    ],
                                    spacing=0,
                                    tight=True,
                                ),
                            ],
                            spacing=10,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        padding=12,
                        radius=16,
                    )
                )
            self.sessions_col.controls = cards

        # Running total bill card at the end of the Dialysis page
        self.total_bill_slot.content = styled_card(
            ft.Row(
                [
                    ft.Column(
                        [
                            ft.Text("TOTAL DIALYSIS BILL (TAKA)", size=10, weight=ft.FontWeight.W_600, color=ft.Colors.with_opacity(0.85, ft.Colors.WHITE)),
                            ft.Text(format_taka(total_bill), size=26, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                            ft.Text(
                                f"{count} session{'s' if count != 1 else ''} • {total_water:.2f} L total water out",
                                size=11,
                                color=ft.Colors.with_opacity(0.85, ft.Colors.WHITE),
                            ),
                        ],
                        spacing=3,
                        expand=True,
                    ),
                    ft.Container(
                        content=ft.Icon(ft.Icons.RECEIPT_LONG_ROUNDED, color=PRIMARY, size=24),
                        width=46,
                        height=46,
                        bgcolor=ft.Colors.WHITE,
                        border_radius=14,
                        alignment=ft.Alignment.CENTER,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=18,
            radius=20,
            gradient=HERO_GRADIENT,
        )

    def refresh(self) -> None:
        self._populate()
        self.page.update()

    def _pick_date(self, e) -> None:
        def picked(iso_date: str):
            self.selected_date = iso_date
            self.refresh()

        open_date_picker(self.page, self.selected_date, picked)

    def _parse_optional_float(self, val: Optional[str]) -> Optional[float]:
        s = (val or "").strip()
        if not s:
            return None
        return float(s)

    def _save_session(self, e) -> None:
        try:
            weight = self._parse_optional_float(self.weight_tf.value)
            water_out = self._parse_optional_float(self.water_tf.value)
            bill = self._parse_optional_float(self.bill_tf.value) or 0.0
            notes = (self.notes_tf.value or "").strip() or None

            if weight is None and water_out is None and bill == 0.0:
                show_snack(self.page, "Enter weight, water output, or bill amount", DANGER)
                return

            add_dialysis(self.selected_date, weight, water_out, bill, notes=notes)
            self.weight_tf.value = ""
            self.water_tf.value = ""
            self.bill_tf.value = ""
            self.notes_tf.value = ""
            self.refresh()
            show_snack(self.page, "Dialysis session saved!", SUCCESS)
        except ValueError:
            show_snack(self.page, "Please enter valid numbers (e.g. 70.5)", DANGER)

    def _delete_session(self, record_id: int) -> None:
        delete_dialysis(record_id)
        self.refresh()
        show_snack(self.page, "Session deleted", TEXT_DARK)

    def open_edit_modal(self, record: Optional[Dict] = None) -> None:
        """Open BottomSheet to add or edit a dialysis session."""
        is_edit = record is not None
        d_state = {"val": record["entry_date"] if is_edit else self.selected_date}
        modal_date_txt = ft.Text(d_state["val"], size=13, weight=ft.FontWeight.W_600, color=PRIMARY)

        w_tf = rounded_input(
            "Weight (kg)",
            value=str(record["weight"]) if is_edit and record.get("weight") is not None else "",
            input_filter=DECIMAL_FILTER(),
            keyboard_type=ft.KeyboardType.NUMBER,
            expand=True,
        )
        water_tf = rounded_input(
            "Water Output (L)",
            value=str(record["water_output"]) if is_edit and record.get("water_output") is not None else "",
            input_filter=DECIMAL_FILTER(),
            keyboard_type=ft.KeyboardType.NUMBER,
            expand=True,
        )
        b_tf = rounded_input(
            f"Bill ({CURRENCY})",
            value=str(record["bill_amount"]) if is_edit and record.get("bill_amount") is not None else "",
            input_filter=DECIMAL_FILTER(),
            keyboard_type=ft.KeyboardType.NUMBER,
        )
        n_tf = rounded_input("Notes", value=(record.get("notes") or "") if is_edit else "")

        def pick_modal_date(_):
            def picked(iso_date: str):
                d_state["val"] = iso_date
                modal_date_txt.value = iso_date
                self.page.update()

            open_date_picker(self.page, d_state["val"], picked)

        sheet_ref: Dict[str, Optional[ft.BottomSheet]] = {"sheet": None}

        def save_modal(_):
            try:
                dt_str = to_date_str(date.fromisoformat(d_state["val"]))
                w = self._parse_optional_float(w_tf.value)
                wat = self._parse_optional_float(water_tf.value)
                b = self._parse_optional_float(b_tf.value) or 0.0
                n = (n_tf.value or "").strip() or None
                if is_edit:
                    update_dialysis(record["id"], dt_str, w, wat, b, notes=n)
                else:
                    add_dialysis(dt_str, w, wat, b, notes=n)
                close_dialog(self.page, sheet_ref["sheet"])
                self.refresh()
                show_snack(self.page, "Session updated!" if is_edit else "Session saved!", SUCCESS)
            except ValueError:
                show_snack(self.page, "Please enter valid numeric fields", DANGER)

        sheet = ft.BottomSheet(
            show_drag_handle=True,
            scrollable=True,
            bgcolor=SURFACE,
            content=ft.Container(
                padding=ft.Padding.only(left=18, right=18, bottom=22, top=4),
                content=ft.Column(
                    [
                        ft.Row(
                            [
                                ft.Text("Edit Dialysis Session" if is_edit else "New Dialysis Session", size=17, weight=ft.FontWeight.BOLD, color=TEXT_DARK, expand=True),
                                ft.Container(
                                    content=ft.Row(
                                        [
                                            ft.Icon(ft.Icons.CALENDAR_TODAY_ROUNDED, size=14, color=PRIMARY),
                                            modal_date_txt,
                                        ],
                                        spacing=5,
                                    ),
                                    bgcolor=PRIMARY_SOFT,
                                    padding=ft.Padding.symmetric(horizontal=10, vertical=7),
                                    border_radius=10,
                                    on_click=pick_modal_date,
                                ),
                            ],
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        ft.Row([w_tf, water_tf], spacing=10),
                        b_tf,
                        n_tf,
                        ft.FilledButton(
                            content="Update Session" if is_edit else "Save Session",
                            icon=ft.Icons.CHECK_ROUNDED,
                            on_click=save_modal,
                            style=ft.ButtonStyle(
                                bgcolor=PRIMARY,
                                color=ft.Colors.WHITE,
                                shape=ft.RoundedRectangleBorder(radius=14),
                                padding=ft.Padding.symmetric(vertical=14),
                            ),
                        ),
                    ],
                    spacing=10,
                    tight=True,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                ),
            ),
        )
        sheet_ref["sheet"] = sheet
        open_dialog(self.page, sheet)


# ===========================================================================
# REPORTS & DEVICE FILES VIEW
# ===========================================================================
REPORT_CATEGORIES = [
    "All",
    "With Files",
    "Blood Test",
    "Urine Test",
    "Dialysis Report",
    "Doctor Note",
    "Prescription",
    "Other",
]

REPORT_STYLE = {
    "Blood Test": (ft.Icons.BLOODTYPE_ROUNDED, DANGER, DANGER_SOFT),
    "Urine Test": (ft.Icons.SCIENCE_ROUNDED, WARNING, WARNING_SOFT),
    "Dialysis Report": (ft.Icons.WATER_DROP_ROUNDED, INFO, INFO_SOFT),
    "Doctor Note": (ft.Icons.MEDICAL_INFORMATION_ROUNDED, PRIMARY, PRIMARY_SOFT),
    "Prescription": (ft.Icons.MEDICATION_ROUNDED, SUCCESS, SUCCESS_SOFT),
    "Other": (ft.Icons.DESCRIPTION_ROUNDED, TEXT_MUTED, BG),
}


class ReportsView:
    """Phone-first Medical Reports & Device Files section."""

    def __init__(self, page: ft.Page, file_picker: Optional[ft.FilePicker] = None):
        self.page = page
        self.file_picker = file_picker or ft.FilePicker()
        if hasattr(page, "services") and self.file_picker not in page.services:
            page.services.append(self.file_picker)

        self.active_filter = "All"
        self.search_query = ""

        self.filter_row = ft.Row(spacing=6, scroll=ft.ScrollMode.AUTO)
        self.reports_col = ft.Column(spacing=10, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        self.device_files_badge = ft.Container()
        self.search_tf = ft.TextField(
            hint_text="Search reports, files, or findings...",
            prefix_icon=ft.Icons.SEARCH_ROUNDED,
            text_size=13,
            dense=True,
            filled=True,
            fill_color=SURFACE,
            border=ft.InputBorder.OUTLINE,
            content_padding=ft.Padding.symmetric(horizontal=12, vertical=9),
            on_change=self._on_search_change,
        )

    def build(self) -> ft.Control:
        self._populate()
        return ft.Column(
            [
                # Header
                ft.Row(
                    [
                        ft.Column(
                            [
                                ft.Text("Medical Reports", size=22, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                                ft.Text("Lab tests, prescriptions & device files", size=12, color=TEXT_MUTED),
                            ],
                            spacing=1,
                            expand=True,
                        ),
                        ft.Container(
                            content=ft.Row(
                                [
                                    ft.Icon(ft.Icons.ADD_ROUNDED, size=15, color=ft.Colors.WHITE),
                                    ft.Text("Add Report", size=12, weight=ft.FontWeight.W_600, color=ft.Colors.WHITE),
                                ],
                                spacing=4,
                            ),
                            bgcolor=PRIMARY,
                            padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                            border_radius=20,
                            on_click=lambda _: self.open_report_modal(),
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),

                # Direct device memory upload section
                styled_card(
                    ft.Row(
                        [
                            icon_badge(ft.Icons.UPLOAD_FILE_ROUNDED, PRIMARY, PRIMARY_SOFT, box_size=44, icon_size=22),
                            ft.Column(
                                [
                                    ft.Row(
                                        [
                                            ft.Text("Device Files", size=14, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                                            self.device_files_badge,
                                        ],
                                        spacing=6,
                                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                    ),
                                    ft.Text("Add PDFs, scans, or images from device memory", size=11, color=TEXT_MUTED),
                                ],
                                spacing=2,
                                expand=True,
                            ),
                            ft.FilledButton(
                                content="Browse",
                                icon=ft.Icons.FOLDER_OPEN_ROUNDED,
                                on_click=self._pick_device_files_direct,
                                style=ft.ButtonStyle(
                                    bgcolor=PRIMARY_SOFT,
                                    color=PRIMARY,
                                    shape=ft.RoundedRectangleBorder(radius=12),
                                    padding=ft.Padding.symmetric(horizontal=12, vertical=10),
                                ),
                            ),
                        ],
                        spacing=10,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    padding=13,
                    radius=16,
                    border_color=ft.Colors.with_opacity(0.22, PRIMARY),
                ),

                # Category filter pills
                self.filter_row,

                # Search box (stretched to full phone width)
                self.search_tf,

                # Reports list
                self.reports_col,
                ft.Container(height=74),
            ],
            spacing=12,
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            expand=True,
        )

    def _populate(self) -> None:
        all_files_count = len(get_reports(report_type="With Files"))
        self.device_files_badge.content = pill_badge(
            f"{all_files_count} saved", PRIMARY, PRIMARY_SOFT, size=10
        )

        pills = []
        for cat in REPORT_CATEGORIES:
            is_sel = cat == self.active_filter
            pills.append(
                ft.Container(
                    content=ft.Text(
                        cat,
                        size=12,
                        weight=ft.FontWeight.W_600,
                        color=ft.Colors.WHITE if is_sel else TEXT_MUTED,
                    ),
                    bgcolor=PRIMARY if is_sel else SURFACE,
                    border=None if is_sel else ft.Border.all(1, BORDER_SUBTLE),
                    padding=ft.Padding.symmetric(horizontal=12, vertical=7),
                    border_radius=20,
                    on_click=lambda _, c=cat: self._set_filter(c),
                )
            )
        self.filter_row.controls = pills

        reports = get_reports(report_type=self.active_filter, search=self.search_query)
        if not reports:
            self.reports_col.controls = [
                styled_card(
                    ft.Column(
                        [
                            ft.Icon(ft.Icons.DESCRIPTION_OUTLINED, size=32, color=PRIMARY_LIGHT),
                            ft.Text("No reports found", size=13, weight=ft.FontWeight.W_600, color=TEXT_DARK),
                            ft.Text(
                                "Tap 'Browse' to add files from your device or '+ Add Report' above.",
                                size=11,
                                color=TEXT_MUTED,
                                text_align=ft.TextAlign.CENTER,
                            ),
                        ],
                        spacing=6,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    padding=22,
                )
            ]
            return

        cards = []
        for r in reports:
            ico, fg, bg = REPORT_STYLE.get(r["report_type"], REPORT_STYLE["Other"])
            title_txt = (r.get("title") or "").strip() or r["report_type"]
            notes_txt = (r.get("notes") or "").strip()
            file_name = (r.get("file_name") or "").strip()
            file_path = (r.get("file_path") or "").strip()
            file_size = format_file_size(r.get("file_size"))

            attachment_row = None
            if file_name:
                label = f"{file_name} ({file_size})" if file_size else file_name
                attachment_row = ft.Row(
                    [
                        ft.Container(
                            content=ft.Row(
                                [
                                    ft.Icon(
                                        ft.Icons.IMAGE_ROUNDED if is_image_file(file_name) else ft.Icons.ATTACH_FILE_ROUNDED,
                                        size=13,
                                        color=PRIMARY,
                                    ),
                                    ft.Text(
                                        label,
                                        size=11,
                                        weight=ft.FontWeight.W_600,
                                        color=PRIMARY,
                                        max_lines=1,
                                        overflow=ft.TextOverflow.ELLIPSIS,
                                        expand=True,
                                    ),
                                ],
                                spacing=5,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                            bgcolor=PRIMARY_SOFT,
                            padding=ft.Padding.symmetric(horizontal=9, vertical=5),
                            border_radius=10,
                            expand=True,
                            on_click=lambda _, fp=file_path: open_device_file(self.page, fp),
                        ),
                        ft.Container(
                            content=ft.Text("Open", size=11, weight=ft.FontWeight.W_600, color=ft.Colors.WHITE),
                            bgcolor=PRIMARY,
                            padding=ft.Padding.symmetric(horizontal=10, vertical=5),
                            border_radius=10,
                            on_click=lambda _, fp=file_path: open_device_file(self.page, fp),
                        ),
                    ],
                    spacing=6,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                )

            cards.append(
                styled_card(
                    ft.Column(
                        [
                            ft.Row(
                                [
                                    icon_badge(ico, fg, bg),
                                    ft.Column(
                                        [
                                            ft.Text(title_txt, size=14, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                                            ft.Row(
                                                [
                                                    pill_badge(r["report_type"], fg, bg, size=10),
                                                    ft.Text(r["entry_date"], size=11, color=TEXT_MUTED),
                                                ],
                                                spacing=6,
                                            ),
                                        ],
                                        spacing=4,
                                        expand=True,
                                    ),
                                    ft.Row(
                                        [
                                            ft.IconButton(
                                                icon=ft.Icons.EDIT_OUTLINED,
                                                icon_size=18,
                                                icon_color=TEXT_MUTED,
                                                tooltip="Edit",
                                                on_click=lambda _, rec=r: self.open_report_modal(rec),
                                            ),
                                            ft.IconButton(
                                                icon=ft.Icons.DELETE_OUTLINE_ROUNDED,
                                                icon_size=18,
                                                icon_color=DANGER,
                                                tooltip="Delete",
                                                on_click=lambda _, rid=r["id"]: self._delete_report(rid),
                                            ),
                                        ],
                                        spacing=0,
                                        tight=True,
                                    ),
                                ],
                                spacing=10,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                            *([ft.Text(notes_txt, size=12, color=TEXT_MUTED, max_lines=3, overflow=ft.TextOverflow.ELLIPSIS)] if notes_txt else []),
                            *([attachment_row] if attachment_row else []),
                        ],
                        spacing=8,
                        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                    ),
                    padding=14,
                    radius=16,
                    on_click=lambda _, rec=r: self._open_detail_dialog(rec),
                )
            )
        self.reports_col.controls = cards

    def refresh(self) -> None:
        self._populate()
        self.page.update()

    def _set_filter(self, category: str) -> None:
        self.active_filter = category
        self.refresh()

    def _on_search_change(self, e) -> None:
        self.search_query = e.control.value or ""
        self.refresh()

    def _delete_report(self, record_id: int) -> None:
        delete_report(record_id)
        self.refresh()
        show_snack(self.page, "Report deleted", TEXT_DARK)

    async def _pick_device_files_direct(self, e) -> None:
        """Pick one or more files from device memory and add them to Reports."""
        try:
            files = await self.file_picker.pick_files(
                dialog_title="Select Medical Files from Device",
                allow_multiple=True,
                with_data=True,
            )
        except Exception as ex:
            show_snack(self.page, f"Could not open file picker: {ex}", DANGER)
            return

        if not files:
            return

        default_type = (
            self.active_filter
            if self.active_filter not in ("All", "With Files")
            else "Other"
        )
        added = self.save_picked_files(files, report_type=default_type)
        self.refresh()
        show_snack(
            self.page,
            f"Added {added} file{'s' if added != 1 else ''} from device!",
            SUCCESS,
        )

    def save_picked_files(self, files: List, report_type: str = "Other", entry_date: Optional[str] = None) -> int:
        """Store picked device files into attachments/ and save report records."""
        dt = entry_date or today_str()
        count = 0
        for pf in files:
            meta = store_picked_file(pf)
            add_report(
                dt,
                report_type,
                notes="Added from device memory",
                title=meta["file_name"],
                file_name=meta["file_name"],
                file_path=meta["file_path"],
                file_size=meta["file_size"],
            )
            count += 1
        return count

    def _open_detail_dialog(self, r: Dict) -> None:
        title_txt = (r.get("title") or "").strip() or r["report_type"]
        file_name = (r.get("file_name") or "").strip()
        file_path = (r.get("file_path") or "").strip()
        preview_controls: List[ft.Control] = []

        if file_path and os.path.exists(file_path):
            if is_image_file(file_path):
                preview_controls.append(
                    ft.Container(
                        content=ft.Image(src=file_path, fit=ft.BoxFit.CONTAIN, height=180),
                        border_radius=12,
                        clip_behavior=ft.ClipBehavior.HARD_EDGE,
                        bgcolor=BG,
                    )
                )
            preview_controls.append(
                ft.FilledButton(
                    content=f"Open {file_name or 'File'}",
                    icon=ft.Icons.OPEN_IN_NEW_ROUNDED,
                    on_click=lambda _: open_device_file(self.page, file_path),
                    style=ft.ButtonStyle(bgcolor=PRIMARY_SOFT, color=PRIMARY),
                )
            )

        dlg = ft.AlertDialog(
            title=ft.Text(title_txt, size=16, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
            content=ft.Column(
                [
                    ft.Text(f"{r['report_type']} • {r['entry_date']}", size=12, color=PRIMARY, weight=ft.FontWeight.W_600),
                    ft.Divider(height=1),
                    ft.Text((r.get("notes") or "").strip() or "No notes recorded.", size=13, color=TEXT_DARK),
                    *preview_controls,
                ],
                spacing=10,
                tight=True,
                width=320,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
            actions=[
                ft.TextButton("Edit", on_click=lambda _: (close_dialog(self.page, dlg), self.open_report_modal(r))),
                ft.TextButton("Close", on_click=lambda _: close_dialog(self.page, dlg)),
            ],
        )
        open_dialog(self.page, dlg)

    def open_report_modal(self, record: Optional[Dict] = None) -> None:
        """Open BottomSheet to add or edit a medical report with optional device file."""
        is_edit = record is not None
        r_date = {"val": record["entry_date"] if is_edit else today_str()}
        attachment = {
            "file_name": record.get("file_name") if is_edit else None,
            "file_path": record.get("file_path") if is_edit else None,
            "file_size": record.get("file_size") if is_edit else None,
        }

        date_txt = ft.Text(r_date["val"], size=13, weight=ft.FontWeight.W_600, color=PRIMARY)
        attach_txt = ft.Text(
            attachment["file_name"] or "No file attached",
            size=12,
            color=TEXT_DARK if attachment["file_name"] else TEXT_MUTED,
            max_lines=1,
            overflow=ft.TextOverflow.ELLIPSIS,
            expand=True,
        )
        clear_file_btn = ft.IconButton(
            icon=ft.Icons.CLOSE_ROUNDED,
            icon_size=16,
            icon_color=DANGER,
            visible=bool(attachment["file_name"]),
            tooltip="Remove attachment",
        )

        r_title = rounded_input(
            "Report Title (optional)",
            value=(record.get("title") or "") if is_edit else "",
            hint="e.g. Monthly Renal Panel",
        )
        r_type = ft.Dropdown(
            label="Report Type",
            value=record["report_type"] if is_edit else "Blood Test",
            options=[
                ft.dropdown.Option(c)
                for c in REPORT_CATEGORIES
                if c not in ("All", "With Files")
            ],
            filled=True,
            fill_color=BG,
            border=ft.InputBorder.OUTLINE,
            text_size=13,
            dense=True,
            expand=True,
        )
        r_notes = rounded_input(
            "Findings / Results / Notes",
            value=(record.get("notes") or "") if is_edit else "",
            hint="Creatinine, Hb, Potassium, Doctor comments...",
            multiline=True,
            min_lines=3,
        )

        def pick_r_date(_):
            def picked(iso_date: str):
                r_date["val"] = iso_date
                date_txt.value = iso_date
                self.page.update()

            open_date_picker(self.page, r_date["val"], picked)

        async def attach_from_device(_):
            try:
                files = await self.file_picker.pick_files(
                    dialog_title="Attach File from Device",
                    allow_multiple=False,
                    with_data=True,
                )
            except Exception as ex:
                show_snack(self.page, f"Could not open file picker: {ex}", DANGER)
                return
            if not files:
                return
            meta = store_picked_file(files[0])
            attachment.update(meta)
            attach_txt.value = meta["file_name"]
            attach_txt.color = TEXT_DARK
            clear_file_btn.visible = True
            if not (r_title.value or "").strip():
                r_title.value = meta["file_name"]
            self.page.update()

        def clear_attachment(_):
            attachment["file_name"] = None
            attachment["file_path"] = None
            attachment["file_size"] = None
            attach_txt.value = "No file attached"
            attach_txt.color = TEXT_MUTED
            clear_file_btn.visible = False
            self.page.update()

        clear_file_btn.on_click = clear_attachment

        sheet_ref: Dict[str, Optional[ft.BottomSheet]] = {"sheet": None}

        def save_clicked(_):
            rtype = r_type.value
            title_val = (r_title.value or "").strip() or None
            notes_val = (r_notes.value or "").strip()
            if not rtype:
                show_snack(self.page, "Select a report type", DANGER)
                return

            if is_edit:
                update_report(
                    record["id"],
                    r_date["val"],
                    rtype,
                    notes_val,
                    title=title_val,
                    file_name=attachment["file_name"],
                    file_path=attachment["file_path"],
                    file_size=attachment["file_size"],
                )
            else:
                add_report(
                    r_date["val"],
                    rtype,
                    notes_val,
                    title=title_val,
                    file_name=attachment["file_name"],
                    file_path=attachment["file_path"],
                    file_size=attachment["file_size"],
                )

            close_dialog(self.page, sheet_ref["sheet"])
            self.refresh()
            show_snack(self.page, "Report updated!" if is_edit else "Report saved!", SUCCESS)

        attach_box = ft.Container(
            content=ft.Row(
                [
                    ft.Icon(ft.Icons.ATTACH_FILE_ROUNDED, size=18, color=PRIMARY),
                    attach_txt,
                    clear_file_btn,
                    ft.TextButton("Choose File", on_click=attach_from_device),
                ],
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            bgcolor=BG,
            padding=ft.Padding.symmetric(horizontal=10, vertical=6),
            border_radius=12,
            border=ft.Border.all(1, BORDER_SUBTLE),
        )

        sheet = ft.BottomSheet(
            show_drag_handle=True,
            scrollable=True,
            bgcolor=SURFACE,
            content=ft.Container(
                padding=ft.Padding.only(left=18, right=18, bottom=22, top=4),
                content=ft.Column(
                    [
                        ft.Text("Edit Report" if is_edit else "Add Medical Report", size=17, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                        ft.Row(
                            [
                                r_type,
                                ft.Container(
                                    content=ft.Row(
                                        [
                                            ft.Icon(ft.Icons.CALENDAR_TODAY_ROUNDED, size=14, color=PRIMARY),
                                            date_txt,
                                        ],
                                        spacing=5,
                                    ),
                                    bgcolor=PRIMARY_SOFT,
                                    padding=ft.Padding.symmetric(horizontal=12, vertical=13),
                                    border_radius=10,
                                    on_click=pick_r_date,
                                ),
                            ],
                            spacing=10,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        r_title,
                        r_notes,
                        attach_box,
                        ft.FilledButton(
                            content="Update Report" if is_edit else "Save Report",
                            icon=ft.Icons.CHECK_ROUNDED,
                            on_click=save_clicked,
                            style=ft.ButtonStyle(
                                bgcolor=PRIMARY,
                                color=ft.Colors.WHITE,
                                shape=ft.RoundedRectangleBorder(radius=14),
                                padding=ft.Padding.symmetric(vertical=14),
                            ),
                        ),
                    ],
                    spacing=10,
                    tight=True,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                ),
            ),
        )
        sheet_ref["sheet"] = sheet
        open_dialog(self.page, sheet)


# ===========================================================================
# MAIN APP SHELL (Phone Frame + Bottom Navigation Bar + FAB)
# ===========================================================================
class MedsDialysisApp:
    """Phone-layout app shell matching the reference PNG navigation & cards."""

    def __init__(self, page: ft.Page):
        self.page = page
        self.current_index = 0
        self.file_picker = ft.FilePicker()
        if hasattr(page, "services") and self.file_picker not in page.services:
            page.services.append(self.file_picker)

        self.dashboard_view = DashboardView(page)
        self.dialysis_view = DialysisView(page)
        self.reports_view = ReportsView(page, file_picker=self.file_picker)

        self.switcher = ft.AnimatedSwitcher(
            content=self._tab_control(0),
            duration=220,
            reverse_duration=160,
            switch_in_curve=ft.AnimationCurve.EASE_OUT,
            switch_out_curve=ft.AnimationCurve.EASE_IN,
            transition=ft.AnimatedSwitcherTransition.FADE,
            expand=True,
        )

        self.content_area = ft.Container(
            content=self.switcher,
            expand=True,
            padding=ft.Padding.only(left=16, right=16, top=28, bottom=12),
            bgcolor=BG,
        )

        self.nav_bar = ft.NavigationBar(
            selected_index=0,
            bgcolor=SURFACE,
            indicator_color=PRIMARY_SOFT,
            elevation=0,
            border=ft.Border.only(top=ft.BorderSide(1, BORDER_SUBTLE)),
            on_change=self._on_nav_change,
            destinations=[
                ft.NavigationBarDestination(
                    icon=ft.Icons.HOME_OUTLINED,
                    selected_icon=ft.Icons.HOME_ROUNDED,
                    label="Dashboard",
                ),
                ft.NavigationBarDestination(
                    icon=ft.Icons.WATER_DROP_OUTLINED,
                    selected_icon=ft.Icons.WATER_DROP_ROUNDED,
                    label="Dialysis",
                ),
                ft.NavigationBarDestination(
                    icon=ft.Icons.DESCRIPTION_OUTLINED,
                    selected_icon=ft.Icons.DESCRIPTION_ROUNDED,
                    label="Reports",
                ),
            ],
        )

        self.fab = ft.Container(
            content=ft.Icon(ft.Icons.ADD_ROUNDED, color=ft.Colors.WHITE, size=26),
            width=54,
            height=54,
            border_radius=27,
            gradient=HERO_GRADIENT,
            alignment=ft.Alignment.CENTER,
            shadow=ft.BoxShadow(
                blur_radius=14,
                color=ft.Colors.with_opacity(0.35, PRIMARY),
                offset=ft.Offset(0, 5),
            ),
            right=18,
            bottom=18,
            on_click=self._on_fab_click,
            tooltip="Quick Add",
        )

    def _on_fab_click(self, e) -> None:
        if self.current_index == 0:
            self.dashboard_view.open_entry_modal()
        elif self.current_index == 1:
            self.dialysis_view.open_edit_modal()
        else:
            self.reports_view.open_report_modal()

    def _on_nav_change(self, e) -> None:
        idx = int(e.control.selected_index)
        self.switch_tab(idx)

    def _tab_control(self, idx: int) -> ft.Control:
        if idx == 0:
            ctrl = self.dashboard_view.build()
        elif idx == 1:
            ctrl = self.dialysis_view.build()
        else:
            ctrl = self.reports_view.build()
        ctrl.key = f"tab_{idx}"
        return ctrl

    def switch_tab(self, idx: int) -> None:
        self.current_index = idx
        self.nav_bar.selected_index = idx
        self.switcher.content = self._tab_control(idx)
        self.page.update()

    def build(self) -> ft.Control:
        phone_shell = ft.Container(
            content=ft.Column(
                [
                    ft.Stack(
                        [
                            self.content_area,
                            self.fab,
                        ],
                        expand=True,
                    ),
                    self.nav_bar,
                ],
                spacing=0,
                expand=True,
            ),
            width=430,
            expand=True,
            bgcolor=BG,
            border_radius=0,
            border=ft.Border.symmetric(vertical=ft.BorderSide(1, BORDER_SUBTLE)),
        )

        return ft.Container(
            content=phone_shell,
            expand=True,
            bgcolor=OUTER_BG,
            alignment=ft.Alignment.CENTER,
        )


def main(page: ft.Page) -> None:
    page.title = "Meds & Dialysis Care"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.theme = ft.Theme(color_scheme_seed=PRIMARY)
    page.padding = 0
    page.spacing = 0
    page.bgcolor = OUTER_BG

    if hasattr(page, "window") and page.window is not None:
        page.window.width = 440
        page.window.height = 860
        page.window.min_width = 360
        page.window.min_height = 680

    init_db()
    app = MedsDialysisApp(page)
    page.add(app.build())


if __name__ == "__main__":
    ft.run(main)
