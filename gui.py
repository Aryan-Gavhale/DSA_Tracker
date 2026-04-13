"""Desktop UI for DSA spaced repetition — tabs, theme, scrollable queue."""

from __future__ import annotations

import sys
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import messagebox, ttk

from .core import (
    INTERVAL_DAYS,
    add_session,
    complete_milestone,
    connect,
    delete_session,
    init_db,
    list_due_on,
    list_sessions,
    upcoming_schedule,
)


# --- Visual tokens (light, app-like) ---
COL_BG = "#eef0f4"
COL_SURFACE = "#ffffff"
COL_TEXT = "#0f172a"
COL_MUTED = "#64748b"
COL_ACCENT = "#2563eb"
COL_ACCENT_HOVER = "#1d4ed8"
COL_SUCCESS = "#059669"
COL_DANGER = "#dc2626"
COL_WARN_BG = "#fff7ed"


def _parse_iso_date(s: str) -> date | None:
    s = s.strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def _is_under(widget: tk.Misc, target: tk.Misc) -> bool:
    w: tk.Misc | None = widget
    while w is not None:
        if w == target:
            return True
        try:
            w = w.master  # type: ignore[assignment]
        except tk.TclError:
            break
    return False


class ScrollableFrame(ttk.Frame):
    """Vertical scroll; wheel works when pointer is over this widget or its descendants."""

    def __init__(self, parent: tk.Misc, root: tk.Tk, **kw):
        super().__init__(parent, **kw)
        self._root = root
        self.canvas = tk.Canvas(self, highlightthickness=0, bg=COL_BG)
        self.scrollbar = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=COL_BG)
        self.inner_id = self.canvas.create_window((0, 0), window=self.inner, anchor=tk.NW)

        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.inner.bind("<Configure>", self._on_inner_config)
        self.canvas.bind("<Configure>", self._on_canvas_config)

        def on_wheel(event: tk.Event) -> str | None:
            if not _is_under(event.widget, self.inner) and event.widget != self.canvas:
                return None
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            return "break"

        self._root.bind_all("<MouseWheel>", on_wheel, add="+")

    def _on_inner_config(self, _evt: tk.Event) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_config(self, evt: tk.Event) -> None:
        self.canvas.itemconfig(self.inner_id, width=evt.width)

    def clear(self) -> None:
        for w in self.inner.winfo_children():
            w.destroy()


def _card(parent: tk.Misc, **pack_kw) -> ttk.Frame:
    f = ttk.Frame(parent, padding=(14, 12), style="Card.TFrame")
    f.pack(fill=tk.X, **pack_kw)
    return f


def configure_styles() -> None:
    style = ttk.Style()
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure("App.TFrame", background=COL_BG)
    style.configure("Card.TFrame", background=COL_SURFACE, relief="flat")
    style.configure("TNotebook", background=COL_BG, borderwidth=0)
    style.configure("TNotebook.Tab", padding=(14, 8), font=("Segoe UI", 10))
    style.map("TNotebook.Tab", background=[("selected", COL_SURFACE)])

    style.configure(
        "Title.TLabel",
        background=COL_BG,
        foreground=COL_TEXT,
        font=("Segoe UI", 20, "bold"),
    )
    style.configure(
        "Subtitle.TLabel",
        background=COL_BG,
        foreground=COL_MUTED,
        font=("Segoe UI", 10),
    )
    style.configure("Muted.TLabel", background=COL_BG, foreground=COL_MUTED, font=("Segoe UI", 10))
    style.configure(
        "CardMuted.TLabel",
        background=COL_SURFACE,
        foreground=COL_MUTED,
        font=("Segoe UI", 9),
    )
    style.configure("TLabel", background=COL_SURFACE, foreground=COL_TEXT, font=("Segoe UI", 10))
    style.configure("CardHeader.TLabel", font=("Segoe UI", 11, "bold"), background=COL_SURFACE)

    style.configure("Treeview", font=("Segoe UI", 10), rowheight=26, fieldbackground=COL_SURFACE)
    style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))
    style.map("Treeview", background=[("selected", "#2563eb")])

    style.configure("Ghost.TButton", font=("Segoe UI", 10))


def run_app(data_dir: Path | None = None) -> None:
    conn = connect(data_dir)
    init_db(conn)

    root = tk.Tk()
    root.title("DSA Practice — Spaced repetition")
    root.minsize(780, 560)
    root.geometry("900x640")
    root.configure(bg=COL_BG)

    configure_styles()

    shell = ttk.Frame(root, padding=(20, 16), style="App.TFrame")
    shell.pack(fill=tk.BOTH, expand=True)

    header = ttk.Frame(shell, style="App.TFrame")
    header.pack(fill=tk.X, pady=(0, 12))
    ttk.Label(header, text="DSA practice queue", style="Title.TLabel").pack(anchor=tk.W)
    ttk.Label(
        header,
        text="Reviews at +3, +7, +15, +30, +60 days from the day you log a problem.",
        style="Subtitle.TLabel",
    ).pack(anchor=tk.W, pady=(2, 0))

    status_var = tk.StringVar(value="")

    def set_status(msg: str) -> None:
        status_var.set(msg)

    nb = ttk.Notebook(shell)
    nb.pack(fill=tk.BOTH, expand=True, pady=(8, 0))

    tab_queue = ttk.Frame(nb, padding=0, style="App.TFrame")
    tab_sessions = ttk.Frame(nb, padding=0, style="App.TFrame")
    tab_log = ttk.Frame(nb, padding=0, style="App.TFrame")
    nb.add(tab_queue, text="  Today's queue  ")
    nb.add(tab_sessions, text="  All sessions  ")
    nb.add(tab_log, text="  Log practice  ")

    # ----- Tab: Queue -----
    queue_outer = ttk.Frame(tab_queue, style="App.TFrame", padding=(0, 8, 0, 0))
    queue_outer.pack(fill=tk.BOTH, expand=True)

    queue_toolbar = ttk.Frame(queue_outer, style="App.TFrame")
    queue_toolbar.pack(fill=tk.X, pady=(0, 8))
    due_count_var = tk.StringVar(value="")

    scroll = ScrollableFrame(queue_outer, root, style="App.TFrame")
    scroll.pack(fill=tk.BOTH, expand=True)

    def build_due_row(parent: tk.Misc, item) -> None:
        today = date.today()
        late = (today - item.due_date).days
        bg = COL_WARN_BG if late > 0 else COL_SURFACE
        border = COL_BG if late > 0 else COL_SURFACE
        row = tk.Frame(parent, bg=border, padx=2, pady=2)
        row.pack(fill=tk.X, pady=(0, 8))
        inner = tk.Frame(row, bg=bg, padx=14, pady=12)
        inner.pack(fill=tk.X)

        left = tk.Frame(inner, bg=bg)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        tk.Label(
            left,
            text=item.problem_name,
            font=("Segoe UI", 11, "bold"),
            bg=bg,
            fg=COL_TEXT,
            anchor=tk.W,
        ).pack(anchor=tk.W)

        if late > 0:
            meta = f"+{item.offset_days} day review  ·  due {item.due_date.isoformat()}  ·  {late} day(s) overdue"
        else:
            meta = f"+{item.offset_days} day review  ·  due {item.due_date.isoformat()}"
        tk.Label(
            left,
            text=meta,
            font=("Segoe UI", 9),
            bg=bg,
            fg=COL_MUTED,
            anchor=tk.W,
        ).pack(anchor=tk.W, pady=(6, 0))

        def mark_this() -> None:
            ok = complete_milestone(conn, item.session_id, item.offset_days)
            refresh_queue()
            refresh_sessions()
            if ok:
                set_status(f"Completed review: {item.problem_name} (+{item.offset_days}d).")
            else:
                messagebox.showwarning("Queue", "Could not mark that milestone (already done?).")

        tk.Button(
            inner,
            text="Mark review done",
            font=("Segoe UI", 10, "bold"),
            bg=COL_SUCCESS,
            fg="white",
            activebackground="#047857",
            activeforeground="white",
            relief=tk.FLAT,
            padx=16,
            pady=8,
            cursor="hand2",
            command=mark_this,
        ).pack(side=tk.RIGHT, padx=(12, 0))

    def refresh_queue() -> None:
        scroll.clear()
        today = date.today()
        due = list_due_on(conn, today)
        due_count_var.set(f"{len(due)} due" if due else "All clear")
        if not due:
            tk.Label(
                scroll.inner,
                text="Nothing due today. Log a problem in \"Log practice\" or check back when a review date arrives.",
                font=("Segoe UI", 11),
                bg=COL_BG,
                fg=COL_MUTED,
                wraplength=640,
                justify=tk.LEFT,
            ).pack(anchor=tk.W, pady=24)
        else:
            for d in due:
                build_due_row(scroll.inner, d)
        set_status(f"Queue updated — {today.isoformat()}")

    queue_toolbar_inner = ttk.Frame(queue_toolbar, style="App.TFrame")
    queue_toolbar_inner.pack(fill=tk.X)
    ttk.Label(queue_toolbar_inner, textvariable=due_count_var, style="Subtitle.TLabel").pack(side=tk.LEFT)
    ttk.Button(queue_toolbar_inner, text="Refresh", style="Ghost.TButton", command=refresh_queue).pack(side=tk.RIGHT)

    # ----- Tab: Sessions -----
    sess_paned = ttk.PanedWindow(tab_sessions, orient=tk.HORIZONTAL)
    sess_paned.pack(fill=tk.BOTH, expand=True, pady=(8, 0))

    left_card = ttk.Frame(sess_paned, padding=12, style="App.TFrame")
    right_card = ttk.Frame(sess_paned, padding=12, style="App.TFrame")
    sess_paned.add(left_card, weight=1)
    sess_paned.add(right_card, weight=2)

    ttk.Label(left_card, text="Sessions", style="Subtitle.TLabel").pack(anchor=tk.W, pady=(0, 6))

    tree_frame = ttk.Frame(left_card, style="App.TFrame")
    tree_frame.pack(fill=tk.BOTH, expand=True)
    cols = ("id", "name", "anchor")
    sess_tree = ttk.Treeview(tree_frame, columns=cols, show="headings", height=18, selectmode="browse")
    sess_tree.heading("id", text="ID")
    sess_tree.heading("name", text="Problem")
    sess_tree.heading("anchor", text="Anchor")
    sess_tree.column("id", width=36, stretch=False)
    sess_tree.column("name", width=160)
    sess_tree.column("anchor", width=100)
    sy = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=sess_tree.yview)
    sess_tree.configure(yscrollcommand=sy.set)
    sess_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    sy.pack(side=tk.RIGHT, fill=tk.Y)

    detail_wrap = ttk.Frame(right_card, style="App.TFrame")
    detail_wrap.pack(fill=tk.BOTH, expand=True)
    detail_title = tk.StringVar(value="Select a session")
    ttk.Label(
        detail_wrap,
        textvariable=detail_title,
        style="Subtitle.TLabel",
        font=("Segoe UI", 12, "bold"),
    ).pack(anchor=tk.W, pady=(0, 8))

    milestones_frame = ttk.Frame(detail_wrap, style="App.TFrame")
    milestones_frame.pack(fill=tk.BOTH, expand=True)

    selected_session: dict[str, int | str | None] = {"id": None, "name": None}

    delete_btn = tk.Button(
        detail_wrap,
        text="Remove session",
        font=("Segoe UI", 9),
        bg=COL_SURFACE,
        fg=COL_DANGER,
        activebackground=COL_WARN_BG,
        relief=tk.GROOVE,
        padx=12,
        pady=6,
        state=tk.DISABLED,
    )
    delete_btn.pack(anchor=tk.W, pady=(16, 0))

    def clear_milestones() -> None:
        for w in milestones_frame.winfo_children():
            w.destroy()

    def on_delete() -> None:
        sid = selected_session["id"]
        name = selected_session["name"]
        if sid is None:
            return
        if not messagebox.askyesno(
            "Remove session",
            f"Remove session #{sid} ({name}) and all its milestones?\nThis cannot be undone.",
        ):
            return
        delete_session(conn, int(sid))
        selected_session["id"] = None
        selected_session["name"] = None
        delete_btn.configure(state=tk.DISABLED)
        refresh_sessions()
        refresh_queue()
        set_status(f"Removed session #{sid}.")

    delete_btn.configure(command=on_delete)

    def show_session_detail(_evt: tk.Event | None = None) -> None:
        sel = sess_tree.selection()
        clear_milestones()
        if not sel:
            detail_title.set("Select a session")
            selected_session["id"] = None
            selected_session["name"] = None
            delete_btn.configure(state=tk.DISABLED)
            return
        iid = sel[0]
        sid = int(sess_tree.set(iid, "id"))
        name = str(sess_tree.set(iid, "name"))
        selected_session["id"] = sid
        selected_session["name"] = name
        delete_btn.configure(state=tk.NORMAL)
        detail_title.set(f"{name}  (#{sid})")
        rows = upcoming_schedule(conn, sid)
        today = date.today()
        for off, due, done in rows:
            status = "Done" if done else ("Due" if today >= due else "Upcoming")
            color = COL_MUTED
            if done:
                color = COL_SUCCESS
            elif today >= due and not done:
                color = COL_DANGER
            line = f"+{off:>2}d   {due.isoformat()}   {status}"
            lf = tk.Frame(milestones_frame, bg=COL_BG)
            lf.pack(fill=tk.X, pady=2)
            tk.Label(
                lf,
                text=line,
                font=("Consolas", 10),
                bg=COL_BG,
                fg=color,
                anchor=tk.W,
                padx=10,
                pady=6,
            ).pack(fill=tk.X)

    def refresh_sessions() -> None:
        for i in sess_tree.get_children():
            sess_tree.delete(i)
        for r in list_sessions(conn):
            sess_tree.insert(
                "",
                tk.END,
                values=(r["id"], r["problem_name"], r["anchor_date"]),
            )
        clear_milestones()
        detail_title.set("Select a session")
        selected_session["id"] = None
        selected_session["name"] = None
        delete_btn.configure(state=tk.DISABLED)
        children = sess_tree.get_children()
        if children:
            first = children[0]
            sess_tree.selection_set(first)
            sess_tree.focus(first)
            show_session_detail()

    sess_tree.bind("<<TreeviewSelect>>", show_session_detail)

    sess_btns = ttk.Frame(left_card, style="App.TFrame")
    sess_btns.pack(fill=tk.X, pady=(8, 0))
    ttk.Button(sess_btns, text="Refresh list", style="Ghost.TButton", command=refresh_sessions).pack(side=tk.LEFT)

    # ----- Tab: Log -----
    log_body = ttk.Frame(tab_log, style="App.TFrame", padding=(4, 16, 4, 0))
    log_body.pack(fill=tk.BOTH, expand=True)

    form = _card(log_body, pady=(0, 12))

    ttk.Label(form, text="Problem name", style="CardHeader.TLabel").pack(anchor=tk.W)
    name_var = tk.StringVar()
    name_entry = ttk.Entry(form, textvariable=name_var, width=50, font=("Segoe UI", 11))
    name_entry.pack(fill=tk.X, pady=(6, 14), ipady=4)

    ttk.Label(form, text="Anchor date (when you practiced)", style="CardHeader.TLabel").pack(anchor=tk.W)
    anchor_var = tk.StringVar(value=date.today().isoformat())
    anchor_entry = ttk.Entry(form, textvariable=anchor_var, width=24, font=("Segoe UI", 11))
    anchor_entry.pack(anchor=tk.W, pady=(6, 6), ipady=4)
    ttk.Label(
        form,
        text="Format: YYYY-MM-DD. Use today unless you are backdating.",
        style="CardMuted.TLabel",
    ).pack(anchor=tk.W)

    ttk.Label(
        form,
        text="Next reviews: " + " · ".join(f"+{d}d" for d in INTERVAL_DAYS),
        style="CardMuted.TLabel",
    ).pack(anchor=tk.W, pady=(12, 0))

    def on_log() -> None:
        n = name_var.get().strip()
        if not n:
            messagebox.showinfo("Log practice", "Enter a problem name.")
            return
        ad = _parse_iso_date(anchor_var.get())
        if ad is None:
            messagebox.showerror("Log practice", "Anchor date must be YYYY-MM-DD.")
            return
        sid = add_session(conn, n, ad)
        name_var.set("")
        anchor_var.set(date.today().isoformat())
        refresh_queue()
        refresh_sessions()
        set_status(f"Logged {n!r} — session #{sid}, anchor {ad.isoformat()}.")
        messagebox.showinfo(
            "Schedule started",
            f"Session #{sid}: {n}\nAnchor: {ad.isoformat()}\n\nReviews: "
            + ", ".join(f"+{d}d" for d in INTERVAL_DAYS),
        )
        nb.select(0)

    log_btn_row = ttk.Frame(form, style="Card.TFrame")
    log_btn_row.pack(fill=tk.X, pady=(18, 0))
    tk.Button(
        log_btn_row,
        text="Start review schedule",
        font=("Segoe UI", 11, "bold"),
        bg=COL_ACCENT,
        fg="white",
        activebackground=COL_ACCENT_HOVER,
        activeforeground="white",
        relief=tk.FLAT,
        padx=22,
        pady=10,
        cursor="hand2",
        command=on_log,
    ).pack(anchor=tk.W)

    # ----- Footer -----
    footer = ttk.Frame(shell, style="App.TFrame")
    footer.pack(fill=tk.X, pady=(12, 0))
    ttk.Separator(footer, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 8))
    ttk.Label(footer, textvariable=status_var, style="Subtitle.TLabel").pack(anchor=tk.W)

    def refresh_all() -> None:
        refresh_queue()
        refresh_sessions()

    root.bind("<F5>", lambda _e: refresh_all())
    root.bind("<Control-r>", lambda _e: refresh_all())
    root.bind("<Control-n>", lambda _e: nb.select(2))

    refresh_queue()
    refresh_sessions()
    name_entry.focus_set()
    root.mainloop()


if __name__ == "__main__":
    dd = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    run_app(dd)
