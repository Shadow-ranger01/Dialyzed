"""
Comprehensive normal-user & UI tests for Meds & Dialysis Management App.
Covers SQLite schema/migrations, all CRUD & aggregation flows, everyday BP/O2
charts, dialysis decimal inputs & end-of-page Taka (৳) bill summation,
alignment/stretch checks, device file uploads, and Flet 1.2.2 UI interactions.
"""

import asyncio
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import date, timedelta
import flet as ft


DB = "meds_dialysis.db"
TEST_ATTACH_DIR = "attachments"


def reset_db():
    if os.path.exists(DB):
        os.remove(DB)


errors = []


def check(name: str, cond: bool, detail: str = "") -> None:
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f" -- {detail}" if detail and not cond else ""))
    if not cond:
        errors.append(name)


def collect_text(ctrl) -> str:
    """Recursively extract visible text strings from a Flet control tree."""
    parts = []
    if ctrl is None:
        return ""
    if isinstance(ctrl, ft.Text):
        if ctrl.value is not None:
            parts.append(str(ctrl.value))
    if isinstance(ctrl, ft.TextField):
        if ctrl.value is not None:
            parts.append(str(ctrl.value))
    if isinstance(ctrl, ft.FilledButton) and isinstance(ctrl.content, str):
        parts.append(ctrl.content)
    for attr in ("content", "title"):
        child = getattr(ctrl, attr, None)
        if child is not None and not isinstance(child, str):
            parts.append(collect_text(child))
    for attr in ("controls", "actions"):
        children = getattr(ctrl, attr, None)
        if children:
            for c in children:
                parts.append(collect_text(c))
    return " | ".join(p for p in parts if p)


def find_controls(ctrl, predicate) -> list:
    """Recursively find all Flet controls matching `predicate`."""
    found = []
    if ctrl is None or isinstance(ctrl, str):
        return found
    if predicate(ctrl):
        found.append(ctrl)
    for attr in ("content", "title"):
        child = getattr(ctrl, attr, None)
        if child is not None and not isinstance(child, str):
            found.extend(find_controls(child, predicate))
    for attr in ("controls", "actions"):
        children = getattr(ctrl, attr, None)
        if children:
            for c in children:
                found.extend(find_controls(c, predicate))
    return found


class FakeEvent:
    def __init__(self, control=None):
        self.control = control


class FakePage:
    """Mimics Flet 1.2.2 Page dialog/snackbar/services/window API for UI flow tests."""

    def __init__(self):
        self.title = ""
        self.theme_mode = None
        self.theme = None
        self.padding = 0
        self.spacing = 0
        self.bgcolor = None
        self.window = ft.Window()
        self.services = []
        self.controls = []
        self.dialogs = []
        self.snacks = []
        self.updates = 0

    def add(self, *ctrls):
        self.controls.extend(ctrls)

    def show_dialog(self, dlg):
        if isinstance(dlg, ft.SnackBar):
            self.snacks.append(dlg)
        else:
            self.dialogs.append(dlg)

    def pop_dialog(self):
        if self.dialogs:
            return self.dialogs.pop()
        return None

    def update(self):
        self.updates += 1


class FakeFilePicker:
    """Simulates Flet 1.2.2 async FilePicker.pick_files."""

    def __init__(self, files=None):
        self._files = files or []

    async def pick_files(self, **kwargs):
        return list(self._files)


# ------------------------------------------------------------------
# 1. Imports & legacy DB migration
# ------------------------------------------------------------------
reset_db()

try:
    import database as db
    import main
    check("import database and main", True)
except Exception as e:
    check("import database and main", False, repr(e))
    sys.exit(1)

conn = sqlite3.connect(DB)
conn.execute(
    """
    CREATE TABLE daily_health (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        entry_date TEXT NOT NULL,
        med_time TEXT NOT NULL,
        medication TEXT NOT NULL,
        dose TEXT NOT NULL,
        stock INTEGER DEFAULT 0,
        bp_sys INTEGER,
        bp_dia INTEGER,
        o2_level INTEGER,
        created_at TEXT NOT NULL
    )
    """
)
conn.execute(
    """
    CREATE TABLE dialysis (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        entry_date TEXT NOT NULL,
        weight REAL,
        water_output REAL,
        bill_amount REAL DEFAULT 0,
        created_at TEXT NOT NULL
    )
    """
)
conn.execute(
    """
    CREATE TABLE reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        entry_date TEXT NOT NULL,
        report_type TEXT NOT NULL,
        notes TEXT,
        created_at TEXT NOT NULL
    )
    """
)
conn.commit()
conn.close()

db.init_db()
conn = db.get_connection()
dh_cols = {r["name"] for r in conn.execute("PRAGMA table_info(daily_health)")}
di_cols = {r["name"] for r in conn.execute("PRAGMA table_info(dialysis)")}
rp_cols = {r["name"] for r in conn.execute("PRAGMA table_info(reports)")}
conn.close()
check("migration added daily_health.taken", "taken" in dh_cols)
check("migration added dialysis.notes", "notes" in di_cols)
check("migration added reports.title", "title" in rp_cols)
check("migration added reports.file_path", {"file_name", "file_path", "file_size"} <= rp_cols)


# ------------------------------------------------------------------
# 2. Database CRUD + everyday history + stock toggle
# ------------------------------------------------------------------
reset_db()
db.init_db()

today = date.today().isoformat()
yesterday = (date.today() - timedelta(days=1)).isoformat()

m1 = db.add_daily_health(today, "08:00 AM", "Metformin", "500mg", 10, 122, 80, 98)
m2 = db.add_daily_health(yesterday, "09:00 AM", "Amlodipine", "5mg", 4, 134, 86, 97)
check("add_daily_health works", m1 > 0 and m2 > 0)

toggled = db.toggle_med_taken(m1)
check("toggle_med_taken marks taken and decrements stock", toggled["taken"] == 1 and toggled["stock"] == 9)
untoggled = db.toggle_med_taken(m1)
check("toggle_med_taken untoggles and restores stock", untoggled["taken"] == 0 and untoggled["stock"] == 10)

db.update_daily_health(m1, today, "08:30 AM", "Metformin XR", "500mg", 12, 120, 78, 99)
row_m1 = [r for r in db.get_daily_health(today) if r["id"] == m1][0]
check("update_daily_health updates fields", row_m1["medication"] == "Metformin XR" and row_m1["stock"] == 12)

hist = db.get_vitals_history(today, days=7)
check("get_vitals_history returns 7 days", len(hist) == 7)
check("vitals history includes yesterday and today", hist[-2]["avg_bp_sys"] == 134 and hist[-1]["avg_o2"] == 99)

d1 = db.add_dialysis(today, 70.5, 2.45, 1500.50, notes="Smooth session")
d2 = db.add_dialysis(yesterday, 71.2, 2.05, 1499.50)
ds = db.get_dialysis_summary()
check("dialysis summary count=2", ds["session_count"] == 2)
check("dialysis total bill=3000.00", abs(ds["total_bill"] - 3000.0) < 1e-6)
check("dialysis total water=4.50", abs(ds["total_water_output"] - 4.5) < 1e-6)
db.update_dialysis(d1, today, 69.8, 2.6, 2000.0, notes="Updated")
check("dialysis total after update=3499.50", abs(db.get_dialysis_total() - 3499.5) < 1e-6)

r1 = db.add_report(
    today, "Blood Test", "Creatinine 1.2, K+ 4.4",
    title="Renal Panel", file_name="renal.pdf", file_path="/tmp/renal.pdf", file_size=2048,
)
r2 = db.add_report(yesterday, "Urine Test", "Normal clarity", title="Routine Urine")
check("reports filter by type", len(db.get_reports(report_type="Blood Test")) == 1)
check("reports filter With Files", len(db.get_reports(report_type="With Files")) == 1)
check("reports search by file_name", len(db.get_reports(search="renal.pdf")) == 1)
db.update_report(r1, today, "Blood Test", "Creatinine 1.1", title="Renal Panel Updated")
check("update_report updates title", db.get_reports(report_type="Blood Test")[0]["title"] == "Renal Panel Updated")


# ------------------------------------------------------------------
# 3. Normal-user UI simulation + alignment + Taka + device files
# ------------------------------------------------------------------
reset_db()
page = FakePage()
main.main(page)

check("main(page) sets mobile window width", page.window.width == 440)
check("main(page) adds root phone shell", len(page.controls) == 1)

app = main.MedsDialysisApp(page)
root = app.build()

# Alignment checks on Dashboard
dash_col = app.dashboard_view.build()
check("Dashboard root Column uses STRETCH alignment", dash_col.horizontal_alignment == ft.CrossAxisAlignment.STRETCH)

# Check Dashboard top spacing & fluent AnimatedSwitcher
check("Content area has top padding down from ceiling", app.content_area.padding.top >= 24)
check("App uses AnimatedSwitcher for fluent tab transitions", isinstance(app.switcher, ft.AnimatedSwitcher))

# Patient profile DB + UI entry
app.dashboard_view.open_patient_modal()
p_sheet = page.dialogs[-1]
p_tfs = find_controls(p_sheet, lambda c: isinstance(c, ft.TextField))
p_tfs[0].value = "Rahim Uddin"
p_tfs[1].value = "48"
p_tfs[2].value = "O+"
p_tfs[3].value = "68.5"
p_tfs[4].value = "Dr. Rahman"
p_tfs[5].value = "No known allergies"
p_save = find_controls(p_sheet, lambda c: isinstance(c, ft.FilledButton))[0]
p_save.on_click(FakeEvent(p_save))

dash_after_patient = collect_text(app.content_area)
check("Dashboard greeting shows patient name", "Rahim Uddin" in dash_after_patient)
check("Dashboard shows patient age, blood group & doctor", "Age 48" in dash_after_patient and "O+" in dash_after_patient and "Dr. Rahman" in dash_after_patient)

# --- Flow A: Add Medication + BP + O2 ---
app._on_fab_click(FakeEvent())
sheet = page.dialogs[-1]
sheet_col = sheet.content.content
check("Dashboard modal Column uses STRETCH alignment", sheet_col.horizontal_alignment == ft.CrossAxisAlignment.STRETCH)
tfs = find_controls(sheet, lambda c: isinstance(c, ft.TextField))
tfs[0].value = "07:30 AM"
tfs[1].value = "Lisinopril"
tfs[2].value = "10mg"
tfs[3].value = "15"
tfs[4].value = "124"
tfs[5].value = "82"
tfs[6].value = "98"

save_btn = find_controls(sheet, lambda c: isinstance(c, ft.FilledButton))[0]
save_btn.on_click(FakeEvent(save_btn))

dash_text = collect_text(app.content_area)
check("Dashboard displays newly added medication", "Lisinopril" in dash_text and "Stock: 15" in dash_text)
check("Dashboard displays BP & O2", "124/82" in dash_text and "98%" in dash_text)

# Take med -> decrements stock
take_btns = find_controls(
    app.content_area,
    lambda c: isinstance(c, ft.Container) and getattr(c, "tooltip", "") == "Mark Taken (updates stock)",
)
take_btns[0].on_click(FakeEvent(take_btns[0]))
check("Stock decremented to 14 after taking med", "Stock: 14" in collect_text(app.content_area))

# --- Flow B: Dialysis alignment + Taka (৳) currency + DatePicker fix ---
app.switch_tab(1)
dv = app.dialysis_view
dialysis_col = app.switcher.content
check("Dialysis root Column uses STRETCH alignment", dialysis_col.horizontal_alignment == ft.CrossAxisAlignment.STRETCH)
check("Dialysis bill_tf and notes_tf both expand cleanly", dv.bill_tf.expand == 2 and dv.notes_tf.expand == 3)
check("Dialysis bill label uses Taka symbol (৳)", "৳" in (dv.bill_tf.label or ""))

# Test Dialysis DatePicker opens and updates selected_date cleanly
dv._pick_date(FakeEvent())
dp = page.dialogs[-1]
check("Dialysis _pick_date opens DatePicker", isinstance(dp, ft.DatePicker))
from datetime import datetime as _dt, timezone as _tz
picked_local = _dt(2026, 12, 25, 0, 0).astimezone(_tz.utc)
dp.value = picked_local
dp.on_change(FakeEvent(dp))
page.pop_dialog()
expected_local = picked_local.astimezone().date().isoformat()
check("Dialysis DatePicker updates selected_date accurately across timezones", dv.selected_date == expected_local and dv.date_btn_txt.value == expected_local)

dv.weight_tf.value = "68.5"
dv.water_tf.value = "2.45"
dv.bill_tf.value = "1750.50"
dv.notes_tf.value = "Morning dialysis"
dv._save_session(FakeEvent())

dv.weight_tf.value = "68.0"
dv.water_tf.value = "2.10"
dv.bill_tf.value = "1249.50"
dv._save_session(FakeEvent())

dialysis_text = collect_text(app.content_area)
check("Dialysis total bill summed in Taka (৳3,000.00)", "৳3,000.00" in dialysis_text)
check("Dialysis shows Taka currency without $", "$" not in dialysis_text)
check(
    "Total Dialysis Bill is at the end of Dialysis page",
    "TOTAL DIALYSIS BILL (TAKA)" in collect_text(dialysis_col.controls[-2]),
)

# --- Flow C: Reports alignment + Device Memory File Uploads ---
app.switch_tab(2)
rep_col = app.switcher.content
check("Reports root Column uses STRETCH alignment", rep_col.horizontal_alignment == ft.CrossAxisAlignment.STRETCH)

# Create temporary device files to simulate picking from device memory
tmp_dir = tempfile.mkdtemp(prefix="med_test_device_")
created_attachments = []
try:
    sample_pdf = os.path.join(tmp_dir, "lab_report.pdf")
    with open(sample_pdf, "wb") as f:
        f.write(b"%PDF-1.4 sample")

    sample_png = os.path.join(tmp_dir, "xray_scan.png")
    with open(sample_png, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")

    fake_picker = FakeFilePicker([
        ft.FilePickerFile(id=1, name="lab_report.pdf", size=15, path=sample_pdf),
        ft.FilePickerFile(id=2, name="xray_scan.png", size=8, path=sample_png),
    ])
    app.reports_view.file_picker = fake_picker

    # Trigger direct device file upload flow (async)
    asyncio.run(app.reports_view._pick_device_files_direct(FakeEvent()))
    reports_after_upload = db.get_reports()
    created_attachments = [r["file_path"] for r in reports_after_upload if r.get("file_path")]
    check("Device file upload created 2 report records", len(reports_after_upload) == 2)
    check("Uploaded files copied to local attachments storage", all(os.path.exists(p) for p in created_attachments))

    rep_text = collect_text(app.content_area)
    check("Uploaded filenames appear in Reports UI", "lab_report.pdf" in rep_text and "xray_scan.png" in rep_text)
    check("Device Files badge shows 2 saved", "2 saved" in rep_text)

    # Verify bytes-only fallback (e.g. mobile/web FilePickerFile with bytes and path=None)
    bytes_only_file = ft.FilePickerFile(id=3, name="prescription.txt", size=12, path=None, bytes=b"Rx Amox 500")
    meta_bytes = main.store_picked_file(bytes_only_file)
    created_attachments.append(meta_bytes["file_path"])
    check("Bytes-only device file saved cleanly", os.path.isfile(meta_bytes["file_path"]))

    # Verify Add Report modal Column uses STRETCH alignment
    app._on_fab_click(FakeEvent())
    rep_sheet = page.dialogs[-1]
    check(
        "Report modal Column uses STRETCH alignment",
        rep_sheet.content.content.horizontal_alignment == ft.CrossAxisAlignment.STRETCH,
    )
    page.pop_dialog()

    # Open image report detail dialog -> includes ft.Image preview
    xray_rec = [r for r in reports_after_upload if r["file_name"] == "xray_scan.png"][0]
    app.reports_view._open_detail_dialog(xray_rec)
    detail_dlg = page.dialogs[-1]
    imgs = find_controls(detail_dlg, lambda c: isinstance(c, ft.Image))
    check("Image report detail dialog shows image preview", len(imgs) == 1)
    page.pop_dialog()

finally:
    shutil.rmtree(tmp_dir, ignore_errors=True)
    for p in created_attachments:
        if p and os.path.exists(p):
            os.remove(p)
    if os.path.isdir(TEST_ATTACH_DIR) and not os.listdir(TEST_ATTACH_DIR):
        os.rmdir(TEST_ATTACH_DIR)


# ------------------------------------------------------------------
# Cleanup
# ------------------------------------------------------------------
reset_db()

print()
if errors:
    print(f"{len(errors)} TEST(S) FAILED: {errors}")
    sys.exit(1)
else:
    print("ALL TESTS PASSED")
