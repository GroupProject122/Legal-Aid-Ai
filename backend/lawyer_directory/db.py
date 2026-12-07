"""SQLite persistence for the Legal Aid AI lawyer directory."""
from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import case_store

STATUSES = {
    "imported_unverified",
    "document_submitted",
    "verified",
    "rejected",
    "verification_expired",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize_enrollment(value: str | None) -> str | None:
    if not value:
        return None
    result = re.sub(r"[^A-Z0-9]", "", value.upper())
    return result or None


def clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


@contextmanager
def connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = case_store.connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    # The main application initializes its own tables separately. Opening the shared DB
    # directly here avoids case_store.init_db's legacy context-manager connection leak.
    with connection(db_path) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS lawyers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            enrollment_number TEXT,
            enrollment_number_normalized TEXT,
            enrollment_year INTEGER,
            state_bar_council TEXT,
            state TEXT,
            district TEXT,
            city TEXT,
            office_address TEXT,
            professional_phone TEXT,
            professional_email TEXT,
            phone_public INTEGER NOT NULL DEFAULT 0,
            email_public INTEGER NOT NULL DEFAULT 0,
            credential_status TEXT NOT NULL DEFAULT 'imported_unverified'
                CHECK (credential_status IN (
                    'imported_unverified','document_submitted','verified',
                    'rejected','verification_expired'
                )),
            practice_status TEXT NOT NULL DEFAULT 'unknown',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS lawyer_specializations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lawyer_id INTEGER NOT NULL,
            specialization TEXT NOT NULL,
            FOREIGN KEY(lawyer_id) REFERENCES lawyers(id) ON DELETE CASCADE,
            UNIQUE(lawyer_id, specialization)
        );
        CREATE TABLE IF NOT EXISTS lawyer_sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lawyer_id INTEGER NOT NULL,
            source_name TEXT NOT NULL,
            source_url TEXT,
            source_type TEXT,
            source_record_date TEXT,
            imported_at TEXT NOT NULL,
            FOREIGN KEY(lawyer_id) REFERENCES lawyers(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS lawyer_import_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_name TEXT NOT NULL,
            source_url TEXT,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending','running','completed','failed')),
            records_found INTEGER NOT NULL DEFAULT 0,
            records_created INTEGER NOT NULL DEFAULT 0,
            records_skipped INTEGER NOT NULL DEFAULT 0,
            error_message TEXT,
            created_at TEXT NOT NULL,
            completed_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_lawyers_name ON lawyers(full_name);
        CREATE INDEX IF NOT EXISTS idx_lawyers_state_city ON lawyers(state, city);
        CREATE INDEX IF NOT EXISTS idx_lawyers_enrollment ON lawyers(enrollment_number_normalized);
        CREATE INDEX IF NOT EXISTS idx_lawyer_specs ON lawyer_specializations(specialization);
        CREATE INDEX IF NOT EXISTS idx_lawyer_sources ON lawyer_sources(lawyer_id);
        """)


def add_lawyer(data: dict[str, Any], db_path: Path | None = None) -> int:
    name = clean(data.get("full_name"))
    if not name:
        raise ValueError("Lawyer full name is required.")
    status = data.get("credential_status") or "imported_unverified"
    if status not in STATUSES:
        raise ValueError("Invalid credential status.")
    enrollment = clean(data.get("enrollment_number"))
    normalized = normalize_enrollment(enrollment)
    council = clean(data.get("state_bar_council"))
    specs = []
    seen = set()
    for item in data.get("specializations") or []:
        value = clean(str(item))
        if value and value.casefold() not in seen:
            specs.append(value)
            seen.add(value.casefold())

    now = utc_now()
    with connection(db_path) as conn:
        if normalized and council:
            exists = conn.execute(
                """SELECT id FROM lawyers WHERE enrollment_number_normalized = ?
                   AND LOWER(COALESCE(state_bar_council,'')) = LOWER(?) LIMIT 1""",
                (normalized, council),
            ).fetchone()
            if exists:
                raise ValueError("Duplicate enrollment number for this State Bar Council.")
        cur = conn.execute(
            """INSERT INTO lawyers (
                full_name,enrollment_number,enrollment_number_normalized,enrollment_year,
                state_bar_council,state,district,city,office_address,professional_phone,
                professional_email,phone_public,email_public,credential_status,
                practice_status,created_at,updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                name, enrollment, normalized, data.get("enrollment_year"), council,
                clean(data.get("state")), clean(data.get("district")), clean(data.get("city")),
                clean(data.get("office_address")), clean(data.get("professional_phone")),
                clean(data.get("professional_email")), int(bool(data.get("phone_public"))),
                int(bool(data.get("email_public"))), status,
                clean(data.get("practice_status")) or "unknown", now, now,
            ),
        )
        lawyer_id = int(cur.lastrowid)
        for spec in specs:
            conn.execute(
                "INSERT OR IGNORE INTO lawyer_specializations(lawyer_id,specialization) VALUES (?,?)",
                (lawyer_id, spec),
            )
    return lawyer_id


def _serialize(row: sqlite3.Row, conn: sqlite3.Connection, include_private: bool = False) -> dict[str, Any]:
    item = dict(row)
    rows = conn.execute(
        "SELECT specialization FROM lawyer_specializations WHERE lawyer_id=? ORDER BY specialization COLLATE NOCASE",
        (item["id"],),
    ).fetchall()
    item["specializations"] = [r["specialization"] for r in rows]
    # Contact information is public only when the lawyer has explicitly opted in.
    if not include_private:
        if not item.pop("phone_public", 0):
            item["professional_phone"] = None
        if not item.pop("email_public", 0):
            item["professional_email"] = None
    return item


def get_lawyer(lawyer_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    with connection(db_path) as conn:
        row = conn.execute("SELECT * FROM lawyers WHERE id=?", (lawyer_id,)).fetchone()
        return _serialize(row, conn) if row else None


def search_lawyers(
    *, search: str | None = None, state: str | None = None,
    district: str | None = None, city: str | None = None,
    specialization: str | None = None, limit: int = 20, offset: int = 0,
    db_path: Path | None = None,
) -> dict[str, Any]:
    if not 1 <= limit <= 100 or offset < 0:
        raise ValueError("Invalid pagination values.")
    where, params = [], []
    if clean(search):
        pattern = f"%{clean(search)}%"
        where.append("""(full_name LIKE ? OR COALESCE(enrollment_number,'') LIKE ?
                     OR COALESCE(city,'') LIKE ? OR COALESCE(district,'') LIKE ?)""")
        params.extend([pattern] * 4)
    for column, value in (("state", state), ("district", district), ("city", city)):
        if clean(value):
            where.append(f"LOWER(COALESCE({column},''))=LOWER(?)")
            params.append(clean(value))
    if clean(specialization):
        where.append("""EXISTS (SELECT 1 FROM lawyer_specializations s
                      WHERE s.lawyer_id=lawyers.id AND LOWER(s.specialization)=LOWER(?))""")
        params.append(clean(specialization))
    clause = "WHERE " + " AND ".join(where) if where else ""
    with connection(db_path) as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM lawyers {clause}", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT * FROM lawyers {clause} ORDER BY full_name COLLATE NOCASE LIMIT ? OFFSET ?",
            (*params, limit, offset),
        ).fetchall()
        return {
            "items": [_serialize(row, conn) for row in rows],
            "total": total, "limit": limit, "offset": offset,
            "has_more": offset + len(rows) < total,
        }


def set_credential_status(
    lawyer_id: int, status: str, db_path: Path | None = None
) -> bool:
    if status not in STATUSES:
        raise ValueError("Invalid credential status.")
    with connection(db_path) as conn:
        cur = conn.execute(
            "UPDATE lawyers SET credential_status=?, updated_at=? WHERE id=?",
            (status, utc_now(), lawyer_id),
        )
        return cur.rowcount > 0


def add_source(
    lawyer_id: int, source_name: str, source_url: str | None = None,
    source_type: str | None = None, db_path: Path | None = None,
) -> None:
    with connection(db_path) as conn:
        conn.execute(
            """INSERT INTO lawyer_sources
               (lawyer_id,source_name,source_url,source_type,imported_at)
               VALUES (?,?,?,?,?)""",
            (lawyer_id, source_name, source_url, source_type, utc_now()),
        )
