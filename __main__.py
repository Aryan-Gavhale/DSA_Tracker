"""CLI: python -m dsa_spaced_repetition ..."""

from __future__ import annotations

import argparse
from datetime import date

from .core import (
    INTERVAL_DAYS,
    add_session,
    complete_milestone,
    connect,
    init_db,
    list_due_on,
    list_sessions,
    upcoming_schedule,
)


def _parse_date(s: str) -> date:
    return date.fromisoformat(s)


def main() -> None:
    p = argparse.ArgumentParser(description="DSA spaced repetition (3/7/15/30/60 day reviews)")
    p.add_argument(
        "--data-dir",
        type=str,
        default=None,
        help="Override data directory (default: ~/.dsa_srs)",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    a_add = sub.add_parser("add", help="Log that you practiced a problem (starts review schedule)")
    a_add.add_argument("name", help='Problem name, e.g. "Two Sum"')
    a_add.add_argument(
        "--date",
        type=str,
        default=None,
        help="Anchor date YYYY-MM-DD (default: today)",
    )

    sub.add_parser("due", help="List problems due for review today (or overdue)")

    a_done = sub.add_parser("done", help="Mark a review milestone complete")
    a_done.add_argument("session_id", type=int)
    a_done.add_argument(
        "offset",
        type=int,
        choices=list(INTERVAL_DAYS),
        help="Which interval (3, 7, 15, 30, or 60)",
    )

    sub.add_parser("list", help="List all sessions (newest first)")

    a_up = sub.add_parser("upcoming", help="Show schedule for a session")
    a_up.add_argument("session_id", type=int)

    sub.add_parser("gui", help="Open desktop window (Tkinter)")

    args = p.parse_args()
    from pathlib import Path

    data = Path(args.data_dir) if args.data_dir else None
    conn = connect(data)
    init_db(conn)

    if args.cmd == "add":
        anchor = _parse_date(args.date) if args.date else date.today()
        sid = add_session(conn, args.name, anchor)
        print(f"Session #{sid}: {args.name!r} - anchor {anchor.isoformat()}")
        print("Reviews due on: " + ", ".join(f"+{d}d" for d in INTERVAL_DAYS))
    elif args.cmd == "due":
        due = list_due_on(conn)
        if not due:
            print("Nothing due today. Nice.")
            return
        print(f"Due on or before {date.today().isoformat()}:\n")
        for d in due:
            late = (date.today() - d.due_date).days
            late_s = f" ({late}d overdue)" if late > 0 else ""
            print(
                f"  [{d.session_id}] {d.problem_name}  +{d.offset_days}d  "
                f"due {d.due_date.isoformat()}{late_s}"
            )
        print("\nMark done: python -m dsa_spaced_repetition done <session_id> <3|7|15|30|60>")
    elif args.cmd == "done":
        ok = complete_milestone(conn, args.session_id, args.offset)
        print("Marked complete." if ok else "No matching open milestone (check session_id and offset).")
    elif args.cmd == "list":
        for r in list_sessions(conn):
            print(f"  [{r['id']}] {r['problem_name']}  anchor {r['anchor_date']}")
    elif args.cmd == "upcoming":
        rows = upcoming_schedule(conn, args.session_id)
        if not rows:
            print("Unknown session_id.")
            return
        for off, due, done in rows:
            status = "done" if done else "pending"
            print(f"  +{off}d -> {due.isoformat()}  [{status}]")
    elif args.cmd == "gui":
        from .gui import run_app

        run_app(data)


if __name__ == "__main__":
    main()
