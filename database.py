"""
SQLite database module for Meds & Dialysis Management app.
Handles all database operations for daily meds/vitals, dialysis sessions, and medical reports.
"""

import sqlite3
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional


DB_NAME = "meds_dialysis.db"


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """Create and return a database connection with row factory enabled."""
    conn = sqlite3.connect(db_path or DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_column(cur: sqlite3.Cursor, table: str, column: str, definition: str) -> None:
    """Add a column safely if an older database file lacks it."""
    existing = {row["name"] for row in cur.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db(db_path: Optional[str] = None) -> None:
    """Initialize tables and apply lightweight migrations if needed."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_health (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_date TEXT NOT NULL,
                med_time TEXT NOT NULL,
                medication TEXT NOT NULL,
                dose TEXT NOT NULL,
                stock INTEGER DEFAULT 0,
                bp_sys INTEGER,
                bp_dia INTEGER,
                o2_level INTEGER,
                taken INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS dialysis (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_date TEXT NOT NULL,
                weight REAL,
                water_output REAL,
                bill_amount REAL DEFAULT 0,
                notes TEXT,
                created_at TEXT NOT NULL
            )
            """
        )

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_date TEXT NOT NULL,
                report_type TEXT NOT NULL,
                title TEXT,
                notes TEXT,
                file_name TEXT,
                file_path TEXT,
                file_size INTEGER,
                created_at TEXT NOT NULL
            )
            """
        )

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS patient_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                name TEXT DEFAULT '',
                age TEXT DEFAULT '',
                blood_group TEXT DEFAULT '',
                dry_weight REAL,
                doctor_name TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                updated_at TEXT NOT NULL
            )
            """
        )

        # Safe migrations for pre-existing DB files
        _ensure_column(cur, "daily_health", "taken", "INTEGER DEFAULT 0")
        _ensure_column(cur, "dialysis", "notes", "TEXT")
        _ensure_column(cur, "reports", "title", "TEXT")
        _ensure_column(cur, "reports", "file_name", "TEXT")
        _ensure_column(cur, "reports", "file_path", "TEXT")
        _ensure_column(cur, "reports", "file_size", "INTEGER")

        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Daily health / medications
# ---------------------------------------------------------------------------
def add_daily_health(
    entry_date: str,
    med_time: str,
    medication: str,
    dose: str,
    stock: int,
    bp_sys: Optional[int],
    bp_dia: Optional[int],
    o2_level: Optional[int],
    taken: int = 0,
    db_path: Optional[str] = None,
) -> int:
    """Insert a daily health/medication record and return its id."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO daily_health
                (entry_date, med_time, medication, dose, stock, bp_sys, bp_dia, o2_level, taken, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry_date,
                med_time,
                medication,
                dose,
                max(0, int(stock or 0)),
                bp_sys,
                bp_dia,
                o2_level,
                int(bool(taken)),
                datetime.now().isoformat(),
            ),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def update_daily_health(
    record_id: int,
    entry_date: str,
    med_time: str,
    medication: str,
    dose: str,
    stock: int,
    bp_sys: Optional[int],
    bp_dia: Optional[int],
    o2_level: Optional[int],
    db_path: Optional[str] = None,
) -> None:
    """Update an existing daily health/medication record."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE daily_health
            SET entry_date = ?, med_time = ?, medication = ?, dose = ?,
                stock = ?, bp_sys = ?, bp_dia = ?, o2_level = ?
            WHERE id = ?
            """,
            (
                entry_date,
                med_time,
                medication,
                dose,
                max(0, int(stock or 0)),
                bp_sys,
                bp_dia,
                o2_level,
                record_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def toggle_med_taken(record_id: int, db_path: Optional[str] = None) -> Optional[Dict]:
    """Toggle taken status and adjust stock (-1 when taken, +1 when untaken)."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM daily_health WHERE id = ?", (record_id,))
        row = cur.fetchone()
        if not row:
            return None

        currently_taken = bool(row["taken"])
        stock = int(row["stock"] or 0)
        if currently_taken:
            new_taken = 0
            new_stock = stock + 1
        else:
            new_taken = 1
            new_stock = max(0, stock - 1)

        cur.execute(
            "UPDATE daily_health SET taken = ?, stock = ? WHERE id = ?",
            (new_taken, new_stock, record_id),
        )
        conn.commit()
        cur.execute("SELECT * FROM daily_health WHERE id = ?", (record_id,))
        updated = cur.fetchone()
        return dict(updated) if updated else None
    finally:
        conn.close()


def get_daily_health(entry_date: Optional[str] = None, db_path: Optional[str] = None) -> List[Dict]:
    """Fetch daily health records, optionally filtered by date."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        if entry_date:
            cur.execute(
                "SELECT * FROM daily_health WHERE entry_date = ? ORDER BY med_time, id",
                (entry_date,),
            )
        else:
            cur.execute(
                "SELECT * FROM daily_health ORDER BY entry_date DESC, med_time, id DESC"
            )
        return [dict(row) for row in cur.fetchall()]
    finally:
        conn.close()


def delete_daily_health(record_id: int, db_path: Optional[str] = None) -> None:
    """Delete a daily health record by id."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM daily_health WHERE id = ?", (record_id,))
        conn.commit()
    finally:
        conn.close()


def get_health_summary(entry_date: str, db_path: Optional[str] = None) -> Dict:
    """Return summary stats for a given date."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT
                COUNT(*) AS med_count,
                SUM(CASE WHEN COALESCE(taken, 0) = 1 THEN 1 ELSE 0 END) AS taken_count,
                SUM(CASE WHEN stock <= 5 AND medication != 'Vitals Check' THEN 1 ELSE 0 END) AS low_stock_count,
                COALESCE(SUM(stock), 0) AS total_stock,
                AVG(bp_sys) AS avg_bp_sys,
                AVG(bp_dia) AS avg_bp_dia,
                AVG(o2_level) AS avg_o2
            FROM daily_health
            WHERE entry_date = ?
            """,
            (entry_date,),
        )
        row = cur.fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()


def get_vitals_history(end_date: str, days: int = 7, db_path: Optional[str] = None) -> List[Dict]:
    """Return daily averaged BP and O2 readings for the last `days` up to `end_date`."""
    end_dt = date.fromisoformat(end_date)
    start_dt = end_dt - timedelta(days=days - 1)
    start_str = start_dt.isoformat()

    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT
                entry_date,
                AVG(bp_sys) AS avg_bp_sys,
                AVG(bp_dia) AS avg_bp_dia,
                AVG(o2_level) AS avg_o2
            FROM daily_health
            WHERE entry_date BETWEEN ? AND ?
              AND (bp_sys IS NOT NULL OR bp_dia IS NOT NULL OR o2_level IS NOT NULL)
            GROUP BY entry_date
            ORDER BY entry_date ASC
            """,
            (start_str, end_date),
        )
        by_date = {row["entry_date"]: dict(row) for row in cur.fetchall()}
    finally:
        conn.close()

    history = []
    for i in range(days):
        d = (start_dt + timedelta(days=i)).isoformat()
        item = by_date.get(d, {})
        history.append(
            {
                "entry_date": d,
                "avg_bp_sys": item.get("avg_bp_sys"),
                "avg_bp_dia": item.get("avg_bp_dia"),
                "avg_o2": item.get("avg_o2"),
            }
        )
    return history


# ---------------------------------------------------------------------------
# Dialysis
# ---------------------------------------------------------------------------
def add_dialysis(
    entry_date: str,
    weight: Optional[float],
    water_output: Optional[float],
    bill_amount: float,
    notes: Optional[str] = None,
    db_path: Optional[str] = None,
) -> int:
    """Insert a dialysis session record and return its id."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO dialysis
                (entry_date, weight, water_output, bill_amount, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                entry_date,
                weight,
                water_output,
                max(0.0, float(bill_amount or 0.0)),
                notes,
                datetime.now().isoformat(),
            ),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def update_dialysis(
    record_id: int,
    entry_date: str,
    weight: Optional[float],
    water_output: Optional[float],
    bill_amount: float,
    notes: Optional[str] = None,
    db_path: Optional[str] = None,
) -> None:
    """Update an existing dialysis session record."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE dialysis
            SET entry_date = ?, weight = ?, water_output = ?, bill_amount = ?, notes = ?
            WHERE id = ?
            """,
            (
                entry_date,
                weight,
                water_output,
                max(0.0, float(bill_amount or 0.0)),
                notes,
                record_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def get_dialysis(db_path: Optional[str] = None) -> List[Dict]:
    """Fetch all dialysis sessions ordered by date descending."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM dialysis ORDER BY entry_date DESC, id DESC"
        )
        return [dict(row) for row in cur.fetchall()]
    finally:
        conn.close()


def get_dialysis_total(db_path: Optional[str] = None) -> float:
    """Return the sum of all dialysis bill amounts."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute("SELECT COALESCE(SUM(bill_amount), 0) AS total FROM dialysis")
        row = cur.fetchone()
        return float(row["total"]) if row else 0.0
    finally:
        conn.close()


def get_dialysis_summary(db_path: Optional[str] = None) -> Dict:
    """Return aggregate statistics for all dialysis sessions."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT
                COUNT(*) AS session_count,
                COALESCE(SUM(bill_amount), 0) AS total_bill,
                COALESCE(SUM(water_output), 0) AS total_water_output,
                AVG(weight) AS avg_weight
            FROM dialysis
            """
        )
        row = cur.fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()


def delete_dialysis(record_id: int, db_path: Optional[str] = None) -> None:
    """Delete a dialysis session by id."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM dialysis WHERE id = ?", (record_id,))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
def add_report(
    entry_date: str,
    report_type: str,
    notes: Optional[str],
    title: Optional[str] = None,
    file_name: Optional[str] = None,
    file_path: Optional[str] = None,
    file_size: Optional[int] = None,
    db_path: Optional[str] = None,
) -> int:
    """Insert a report record (with optional device file metadata) and return its id."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO reports
                (entry_date, report_type, title, notes, file_name, file_path, file_size, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry_date,
                report_type,
                title,
                notes,
                file_name,
                file_path,
                file_size,
                datetime.now().isoformat(),
            ),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def update_report(
    record_id: int,
    entry_date: str,
    report_type: str,
    notes: Optional[str],
    title: Optional[str] = None,
    file_name: Optional[str] = None,
    file_path: Optional[str] = None,
    file_size: Optional[int] = None,
    db_path: Optional[str] = None,
) -> None:
    """Update an existing report record."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE reports
            SET entry_date = ?, report_type = ?, title = ?, notes = ?,
                file_name = ?, file_path = ?, file_size = ?
            WHERE id = ?
            """,
            (entry_date, report_type, title, notes, file_name, file_path, file_size, record_id),
        )
        conn.commit()
    finally:
        conn.close()


def get_reports(report_type: Optional[str] = None, search: Optional[str] = None, db_path: Optional[str] = None) -> List[Dict]:
    """Fetch reports ordered by date descending, with optional type/search filters."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        query = "SELECT * FROM reports WHERE 1=1"
        params: List = []
        if report_type == "With Files":
            query += " AND COALESCE(file_path, '') != ''"
        elif report_type and report_type != "All":
            query += " AND report_type = ?"
            params.append(report_type)
        if search and search.strip():
            like = f"%{search.strip()}%"
            query += (
                " AND (COALESCE(title, '') LIKE ? OR COALESCE(notes, '') LIKE ?"
                " OR COALESCE(file_name, '') LIKE ? OR report_type LIKE ?)"
            )
            params.extend([like, like, like, like])
        query += " ORDER BY entry_date DESC, id DESC"
        cur.execute(query, params)
        return [dict(row) for row in cur.fetchall()]
    finally:
        conn.close()


def delete_report(record_id: int, db_path: Optional[str] = None) -> None:
    """Delete a report by id."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM reports WHERE id = ?", (record_id,))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Patient Profile (single-row settings/info)
# ---------------------------------------------------------------------------
def get_patient_profile(db_path: Optional[str] = None) -> Dict:
    """Return the patient profile dict, or defaults if not set yet."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM patient_profile WHERE id = 1")
        row = cur.fetchone()
        return dict(row) if row else {
            "id": 1,
            "name": "",
            "age": "",
            "blood_group": "",
            "dry_weight": None,
            "doctor_name": "",
            "notes": "",
        }
    finally:
        conn.close()


def save_patient_profile(
    name: str,
    age: str = "",
    blood_group: str = "",
    dry_weight: Optional[float] = None,
    doctor_name: str = "",
    notes: str = "",
    db_path: Optional[str] = None,
) -> None:
    """Insert or update the single patient profile record (id = 1)."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO patient_profile (id, name, age, blood_group, dry_weight, doctor_name, notes, updated_at)
            VALUES (1, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                age = excluded.age,
                blood_group = excluded.blood_group,
                dry_weight = excluded.dry_weight,
                doctor_name = excluded.doctor_name,
                notes = excluded.notes,
                updated_at = excluded.updated_at
            """,
            (
                name.strip(),
                age.strip(),
                blood_group.strip(),
                dry_weight,
                doctor_name.strip(),
                notes.strip(),
                datetime.now().isoformat(),
            ),
        )
        conn.commit()
    finally:
        conn.close()
