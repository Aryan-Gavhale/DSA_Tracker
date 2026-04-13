"""Spaced repetition schedule: reviews at +3, +7, +15, +30, +60 days from anchor."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

INTERVAL_DAYS = (3, 7, 15, 30, 60)


def _db_path(data_dir: Path | None = None) -> Path:
    base = data_dir or Path.home() / ".dsa_srs"
    base.mkdir(parents=True, exist_ok=True)
    return base / "practice.sqlite3"


def connect(data_dir: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(_db_path(data_dir))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            problem_name TEXT NOT NULL,
            anchor_date TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS milestones (
            session_id INTEGER NOT NULL,
            offset_days INTEGER NOT NULL,
            done INTEGER NOT NULL DEFAULT 0,
            done_date TEXT,
            PRIMARY KEY (session_id, offset_days),
            FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
        );
        """
    )
    conn.commit()


def add_session(conn: sqlite3.Connection, problem_name: str, anchor: date | None = None) -> int:
    anchor = anchor or date.today()
    cur = conn.execute(
        "INSERT INTO sessions (problem_name, anchor_date) VALUES (?, ?)",
        (problem_name.strip(), anchor.isoformat()),
    )
    sid = int(cur.lastrowid)
    for off in INTERVAL_DAYS:
        conn.execute(
            "INSERT INTO milestones (session_id, offset_days, done) VALUES (?, ?, 0)",
            (sid, off),
        )
    conn.commit()
    return sid


def due_milestone_date(anchor: date, offset_days: int) -> date:
    return anchor + timedelta(days=offset_days)


@dataclass
class DueItem:
    session_id: int
    problem_name: str
    anchor_date: date
    offset_days: int
    due_date: date


def list_due_on(conn: sqlite3.Connection, on: date | None = None) -> list[DueItem]:
    on = on or date.today()
    init_db(conn)
    rows = conn.execute(
        """
        SELECT s.id, s.problem_name, s.anchor_date, m.offset_days, m.done
        FROM sessions s
        JOIN milestones m ON m.session_id = s.id
        WHERE m.done = 0
        ORDER BY s.problem_name, m.offset_days
        """
    ).fetchall()
    out: list[DueItem] = []
    for r in rows:
        anchor = date.fromisoformat(str(r["anchor_date"]))
        off = int(r["offset_days"])
        due = due_milestone_date(anchor, off)
        if on >= due:
            out.append(
                DueItem(
                    session_id=int(r["id"]),
                    problem_name=str(r["problem_name"]),
                    anchor_date=anchor,
                    offset_days=off,
                    due_date=due,
                )
            )
    out.sort(key=lambda x: (x.due_date, x.problem_name, x.offset_days))
    return out


def complete_milestone(
    conn: sqlite3.Connection, session_id: int, offset_days: int, when: date | None = None
) -> bool:
    when = when or date.today()
    cur = conn.execute(
        """
        UPDATE milestones
        SET done = 1, done_date = ?
        WHERE session_id = ? AND offset_days = ? AND done = 0
        """,
        (when.isoformat(), session_id, offset_days),
    )
    conn.commit()
    return cur.rowcount > 0


def list_sessions(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    init_db(conn)
    return conn.execute(
        "SELECT id, problem_name, anchor_date FROM sessions ORDER BY id DESC"
    ).fetchall()


def delete_session(conn: sqlite3.Connection, session_id: int) -> bool:
    cur = conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
    conn.commit()
    return cur.rowcount > 0


def upcoming_schedule(conn: sqlite3.Connection, session_id: int) -> list[tuple[int, date, bool]]:
    row = conn.execute(
        "SELECT anchor_date FROM sessions WHERE id = ?", (session_id,)
    ).fetchone()
    if not row:
        return []
    anchor = date.fromisoformat(str(row["anchor_date"]))
    ms = conn.execute(
        "SELECT offset_days, done FROM milestones WHERE session_id = ? ORDER BY offset_days",
        (session_id,),
    ).fetchall()
    return [
        (int(m["offset_days"]), due_milestone_date(anchor, int(m["offset_days"])), bool(m["done"]))
        for m in ms
    ]
