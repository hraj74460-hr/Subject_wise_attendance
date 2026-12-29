import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import csv
import hashlib
import hmac
import secrets
import sys
from pathlib import Path
from datetime import date, timedelta

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
)


# =====================================================
# 1. CONFIGURATION
# =====================================================

APP_NAME = "Subject Attendance Tracker"

# When packaged as an .exe, keep data next to the .exe (not in PyInstaller's temp folder)
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
REPORT_DIR = BASE_DIR / "reports"

USER_FILE = DATA_DIR / "users.csv"
SUBJECT_FILE = DATA_DIR / "subjects.csv"
ATTENDANCE_FILE = DATA_DIR / "subject_attendance.csv"

DATA_DIR.mkdir(exist_ok=True)
REPORT_DIR.mkdir(exist_ok=True)

USER_FIELDS = ["User ID", "Name", "Password Hash"]
SUBJECT_FIELDS = ["User ID", "Subject"]
ATTENDANCE_FIELDS = ["Date", "User ID", "Subject", "Status"]

MIN_PASSWORD_LENGTH = 6
PASS_PERCENT = 75

BG = "#F1F5F9"
NAVY = "#172554"
BLUE = "#2563EB"
WHITE = "#FFFFFF"
TEXT = "#1E293B"
MUTED = "#64748B"
GREEN = "#16A34A"
RED = "#DC2626"
PURPLE = "#9333EA"


def today():
    """Real current date every time (works even if the app stays open past midnight)."""
    return date.today().isoformat()


def clean_id(text):
    return text.strip().lower()


# =====================================================
# 2. PASSWORD HELPERS (salted hashing)
# =====================================================

def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), 100_000
    ).hex()
    return f"{salt}${digest}"


def verify_password(password, stored):
    if not stored or "$" not in stored:
        return False

    salt, digest = stored.split("$", 1)
    new_digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), 100_000
    ).hex()
    return hmac.compare_digest(new_digest, digest)


# =====================================================
# 3. DATA MANAGEMENT
# =====================================================

def _write(path, fields, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _read(path):
    with open(path, "r", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def create_files():
    if not USER_FILE.exists():
        _write(USER_FILE, USER_FIELDS, [])

    if not SUBJECT_FILE.exists():
        _write(SUBJECT_FILE, SUBJECT_FIELDS, [])

    if not ATTENDANCE_FILE.exists():
        _write(ATTENDANCE_FILE, ATTENDANCE_FIELDS, [])


# ---------- users ----------

def load_users():
    return _read(USER_FILE)


def find_user(user_id):
    uid = clean_id(user_id)
    return next((u for u in load_users() if u["User ID"] == uid), None)


def register_user(user_id, name, password):
    users = load_users()
    users.append({
        "User ID": clean_id(user_id),
        "Name": name.strip(),
        "Password Hash": hash_password(password)
    })
    _write(USER_FILE, USER_FIELDS, users)


def change_user_password(user_id, old_password, new_password):
    users = load_users()

    for u in users:
        if u["User ID"] == user_id:
            if not verify_password(old_password, u["Password Hash"]):
                return False
            u["Password Hash"] = hash_password(new_password)
            _write(USER_FILE, USER_FIELDS, users)
            return True

    return False


# ---------- subjects (each user has their own) ----------

def load_subjects(user_id):
    return [
        r["Subject"] for r in _read(SUBJECT_FILE)
        if r["User ID"] == user_id
    ]


def add_subject(user_id, subject):
    rows = _read(SUBJECT_FILE)
    rows.append({"User ID": user_id, "Subject": subject})
    _write(SUBJECT_FILE, SUBJECT_FIELDS, rows)


def delete_subject(user_id, subject):
    rows = [
        r for r in _read(SUBJECT_FILE)
        if not (r["User ID"] == user_id and r["Subject"] == subject)
    ]
    _write(SUBJECT_FILE, SUBJECT_FIELDS, rows)

    records = [
        r for r in load_attendance()
        if not (r["User ID"] == user_id and r["Subject"] == subject)
    ]
    save_attendance(records)


# ---------- attendance (all users in one file) ----------

def load_attendance():
    return _read(ATTENDANCE_FILE)


def save_attendance(records):
    _write(ATTENDANCE_FILE, ATTENDANCE_FIELDS, records)


def my_records(user_id, records=None):
    if records is None:
        records = load_attendance()
    return [r for r in records if r["User ID"] == user_id]


# ---------- statistics ----------

def get_subject_stats(user_id, subject, records=None):
    mine = [
        r for r in my_records(user_id, records)
        if r["Subject"] == subject
    ]

    present = sum(1 for r in mine if r["Status"] == "Present")
    absent = sum(1 for r in mine if r["Status"] == "Absent")
    total = present + absent

    percentage = round(present / total * 100, 1) if total else 0

    return present, absent, total, percentage


def get_overall_stats(user_id, records=None):
    mine = my_records(user_id, records)

    present = sum(1 for r in mine if r["Status"] == "Present")
    absent = sum(1 for r in mine if r["Status"] == "Absent")
    total = present + absent

    percentage = round(present / total * 100, 1) if total else 0

    return present, absent, total, percentage


def get_today_stats(user_id):
    subjects = load_subjects(user_id)
    records = [r for r in my_records(user_id) if r["Date"] == today()]

    present = sum(1 for r in records if r["Status"] == "Present")
    absent = sum(1 for r in records if r["Status"] == "Absent")

    return len(subjects), present, absent


def plan_text(present, total):
    """How many classes can be skipped, or must be attended, to stay at the target."""
    if total == 0:
        return "-"

    if present * 100 >= PASS_PERCENT * total:
        skip = (present * 100) // PASS_PERCENT - total
        return f"Can skip {skip}" if skip > 0 else "On the edge"

    need = -(-(PASS_PERCENT * total - 100 * present) // (100 - PASS_PERCENT))
    return f"Attend next {need}"


# =====================================================
# 4. MAIN WINDOW AND STYLE
# =====================================================

root = tk.Tk()
root.title(APP_NAME)
root.geometry("1250x780")
root.minsize(1050, 650)
root.configure(bg=BG)

content = None
current_user = None  # dict with "User ID" and "Name" while logged in

style = ttk.Style()
style.theme_use("clam")
style.configure(
    "Treeview",
    rowheight=30,
    font=("Arial", 10),
    background=WHITE,
    fieldbackground=WHITE
)
style.configure(
    "Treeview.Heading",
    font=("Arial", 10, "bold"),
    background="#E2E8F0"
)
style.map(
    "Treeview",
    background=[("selected", "#BFDBFE")],
    foreground=[("selected", TEXT)]
)


# =====================================================
# 5. COMMON UI FUNCTIONS
# =====================================================

def uid():
    return current_user["User ID"]


def clear_content():
    root.unbind("<Return>")

    for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        root.unbind_all(seq)

    for widget in root.winfo_children():
        widget.destroy()


def setup_layout():
    global content

    clear_content()

    root.title(APP_NAME)
    root.geometry("1250x780")
    root.configure(bg=BG)

    sidebar = tk.Frame(root, bg=NAVY, width=230)
    sidebar.pack(side="left", fill="y")
    sidebar.pack_propagate(False)

    tk.Label(
        sidebar,
        text="Subject\nTracker",
        font=("Arial", 20, "bold"),
        bg=NAVY,
        fg=WHITE
    ).pack(pady=(35, 35))

    menu = [
        ("Dashboard", show_dashboard),
        ("Subjects", show_subjects),
        ("Attendance", show_attendance),
        ("Reports & Analytics", show_reports),
        ("Settings", show_settings)
    ]

    for title, command in menu:
        tk.Button(
            sidebar,
            text=title,
            font=("Arial", 11),
            bg="#1E3A8A",
            fg=WHITE,
            activebackground=BLUE,
            activeforeground=WHITE,
            relief="flat",
            anchor="w",
            padx=20,
            pady=14,
            cursor="hand2",
            command=command
        ).pack(fill="x", padx=12, pady=5)

    tk.Button(
        sidebar,
        text="Logout",
        font=("Arial", 10, "bold"),
        bg=RED,
        fg=WHITE,
        activebackground=RED,
        activeforeground=WHITE,
        relief="flat",
        pady=10,
        cursor="hand2",
        command=logout
    ).pack(side="bottom", fill="x", padx=12, pady=(0, 20))

    tk.Label(
        sidebar,
        text=f"Logged in as\n{current_user['Name']}",
        font=("Arial", 9, "bold"),
        bg=NAVY,
        fg="#93C5FD"
    ).pack(side="bottom", pady=15)

    content = tk.Frame(root, bg=BG)
    content.pack(side="left", fill="both", expand=True, padx=25, pady=25)


def heading(title, subtitle):
    tk.Label(
        content,
        text=title,
        font=("Arial", 26, "bold"),
        bg=BG,
        fg=TEXT
    ).pack(anchor="w")

    tk.Label(
        content,
        text=subtitle,
        font=("Arial", 11),
        bg=BG,
        fg=MUTED
    ).pack(anchor="w", pady=(5, 20))


def make_button(parent, text, command, color=BLUE):
    return tk.Button(
        parent,
        text=text,
        command=command,
        bg=color,
        fg=WHITE,
        activebackground=color,
        activeforeground=WHITE,
        relief="flat",
        font=("Arial", 10, "bold"),
        padx=15,
        pady=9,
        cursor="hand2"
    )


def make_table(parent, columns, height=10, selectmode="browse"):
    frame = tk.Frame(parent, bg=WHITE)

    tree = ttk.Treeview(
        frame,
        columns=columns,
        show="headings",
        height=height,
        selectmode=selectmode
    )

    for column in columns:
        tree.heading(column, text=column)
        tree.column(column, anchor="center", width=130)

    scrollbar = ttk.Scrollbar(
        frame,
        orient="vertical",
        command=tree.yview
    )

    tree.configure(yscrollcommand=scrollbar.set)

    tree.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")

    return frame, tree


def stat_cards(parent, values, big=27, pad=22):
    row = tk.Frame(parent, bg=BG)
    row.pack(fill="x")

    for title, value, color in values:
        card = tk.Frame(
            row, bg=WHITE, padx=15, pady=pad,
            highlightbackground="#E2E8F0",
            highlightthickness=1
        )
        card.pack(side="left", fill="both", expand=True, padx=5)

        tk.Label(
            card, text=title,
            font=("Arial", 9, "bold"),
            bg=WHITE, fg=MUTED
        ).pack(anchor="w")

        tk.Label(
            card, text=str(value),
            font=("Arial", big, "bold"),
            bg=WHITE, fg=color
        ).pack(anchor="w", pady=8)

    return row


def logout():
    global current_user
    current_user = None
    show_login()


# =====================================================
# 6. DASHBOARD
# =====================================================

def show_dashboard():
    setup_layout()

    subjects, present, absent = get_today_stats(uid())
    _, _, overall_total, overall_pct = get_overall_stats(uid())

    heading("Dashboard", f"Welcome back, {current_user['Name']}!  |  {today()}")

    stat_cards(content, [
        ("MY SUBJECTS", subjects, BLUE),
        ("PRESENT TODAY", present, GREEN),
        ("ABSENT TODAY", absent, RED),
        ("OVERALL ATTENDANCE", f"{overall_pct}%", PURPLE)
    ])

    overview = tk.Frame(content, bg=WHITE, padx=25, pady=25)
    overview.pack(fill="both", expand=True, pady=25)

    tk.Label(
        overview,
        text="Quick Overview",
        font=("Arial", 18, "bold"),
        bg=WHITE,
        fg=TEXT
    ).pack(anchor="w", pady=(0, 15))

    if subjects == 0:
        tk.Label(
            overview,
            text="You have no subjects yet. Open 'Subjects' to add your first one.",
            font=("Arial", 12),
            bg=WHITE,
            fg=MUTED
        ).pack(anchor="w")

        make_button(overview, "ADD SUBJECTS", show_subjects).pack(anchor="w", pady=15)
        return

    tk.Label(
        overview,
        text=f"Classes marked today: {present + absent}   |   Total classes recorded: {overall_total}",
        font=("Arial", 12),
        bg=WHITE,
        fg=MUTED
    ).pack(anchor="w")

    records = load_attendance()
    low = []

    for subject in load_subjects(uid()):
        p, a, total, pct = get_subject_stats(uid(), subject, records)

        if total and pct < PASS_PERCENT:
            low.append(f"{subject} ({pct}%)")

    if low:
        tk.Label(
            overview,
            text=f"Below {PASS_PERCENT}%:  " + ",  ".join(low),
            font=("Arial", 12, "bold"),
            bg=WHITE,
            fg=RED,
            wraplength=800,
            justify="left"
        ).pack(anchor="w", pady=12)
    else:
        tk.Label(
            overview,
            text=f"All subjects are at or above {PASS_PERCENT}%.",
            font=("Arial", 12, "bold"),
            bg=WHITE,
            fg=GREEN
        ).pack(anchor="w", pady=12)

    row = tk.Frame(overview, bg=WHITE)
    row.pack(anchor="w", pady=10)

    make_button(row, "MARK ATTENDANCE", show_attendance, GREEN).pack(side="left", padx=(0, 8))
    make_button(row, "OPEN REPORTS & ANALYTICS", show_reports).pack(side="left")


# =====================================================
# 7. SUBJECT MANAGEMENT
# =====================================================

def show_subjects():
    setup_layout()
    heading("My Subjects", "Add the subjects you want to track, or delete ones you no longer need.")

    form = tk.Frame(content, bg=WHITE, padx=15, pady=15)
    form.pack(fill="x")

    tk.Label(
        form, text="Add New Subject",
        font=("Arial", 15, "bold"),
        bg=WHITE, fg=TEXT
    ).pack(anchor="w", pady=(0, 10))

    row = tk.Frame(form, bg=WHITE)
    row.pack(anchor="w")

    subject_entry = tk.Entry(row, font=("Arial", 12), width=34)
    subject_entry.pack(side="left", ipady=6)
    subject_entry.focus_set()

    panel = tk.Frame(content, bg=WHITE, padx=12, pady=12)
    panel.pack(fill="both", expand=True, pady=15)

    tk.Label(
        panel, text="Subject List",
        font=("Arial", 15, "bold"),
        bg=WHITE, fg=TEXT
    ).pack(anchor="w", pady=8)

    bottom = tk.Frame(panel, bg=WHITE)
    bottom.pack(side="bottom", fill="x", pady=(8, 0))

    table_frame, tree = make_table(
        panel,
        ("Subject", "Present", "Absent", "Classes Held", "Attendance %")
    )
    table_frame.pack(fill="both", expand=True)

    def refresh():
        for item in tree.get_children():
            tree.delete(item)

        records = load_attendance()

        for subject in load_subjects(uid()):
            p, a, total, pct = get_subject_stats(uid(), subject, records)
            tree.insert(
                "", "end", iid=subject,
                values=(subject, p, a, total, f"{pct}%")
            )

    def add():
        subject = " ".join(subject_entry.get().split())

        if not subject:
            messagebox.showwarning("Missing Data", "Type the subject name first.")
            return

        if len(subject) > 40:
            messagebox.showwarning("Too Long", "Use 40 characters or fewer.")
            return

        if any(s.lower() == subject.lower() for s in load_subjects(uid())):
            messagebox.showerror("Duplicate", "You already have this subject.")
            return

        add_subject(uid(), subject)
        subject_entry.delete(0, tk.END)
        refresh()

    def delete():
        selected = tree.selection()

        if not selected:
            messagebox.showwarning("Select Subject", "Select a subject first.")
            return

        subject = selected[0]

        if not messagebox.askyesno(
            "Confirm Delete",
            f"Delete '{subject}' and all its attendance records?"
        ):
            return

        delete_subject(uid(), subject)
        refresh()

    make_button(row, "ADD SUBJECT", add).pack(side="left", padx=10)
    make_button(bottom, "DELETE SELECTED", delete, RED).pack(side="right")

    subject_entry.bind("<Return>", lambda event: add())

    refresh()


# =====================================================
# 8. ATTENDANCE MARKING (3 buttons per subject)
# =====================================================

def show_attendance():
    setup_layout()
    heading(
        "Attendance",
        "Tap Present, Absent or No Class next to each subject - it saves instantly."
    )

    date_var = tk.StringVar(value=today())
    summary_var = tk.StringVar(value="")

    state = {"date": today(), "records": [], "index": {}}
    status_labels = {}
    status_buttons = {}

    status_colors = {
        "Present": GREEN,
        "Absent": RED,
        "No Class": MUTED,
        "Not Marked": "#94A3B8"
    }

    # ---------- top controls ----------
    top = tk.Frame(content, bg=BG)
    top.pack(fill="x", pady=(0, 8))

    tk.Label(
        top, text="Date (YYYY-MM-DD):",
        font=("Arial", 11, "bold"), bg=BG, fg=TEXT
    ).pack(side="left")

    date_entry = tk.Entry(top, textvariable=date_var, font=("Arial", 12), width=12)
    date_entry.pack(side="left", padx=8, ipady=5)

    bulk = tk.Frame(content, bg=BG)
    bulk.pack(fill="x", pady=(0, 8))

    tk.Label(
        content, textvariable=summary_var,
        font=("Arial", 11, "bold"), bg=BG, fg=TEXT
    ).pack(anchor="w", pady=(0, 8))

    # ---------- scrollable subject rows ----------
    panel = tk.Frame(content, bg=WHITE, padx=10, pady=10)
    panel.pack(fill="both", expand=True)

    canvas = tk.Canvas(panel, bg=WHITE, highlightthickness=0)
    scrollbar = ttk.Scrollbar(panel, orient="vertical", command=canvas.yview)
    rows_frame = tk.Frame(canvas, bg=WHITE)

    window_id = canvas.create_window((0, 0), window=rows_frame, anchor="nw")

    rows_frame.bind(
        "<Configure>",
        lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
    )
    canvas.bind(
        "<Configure>",
        lambda e: canvas.itemconfig(window_id, width=e.width)
    )
    canvas.configure(yscrollcommand=scrollbar.set)

    canvas.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")

    def on_wheel(event):
        try:
            if event.num == 4:
                step = -1
            elif event.num == 5:
                step = 1
            else:
                step = -1 if event.delta > 0 else 1
            canvas.yview_scroll(step, "units")
        except tk.TclError:
            pass

    root.bind_all("<MouseWheel>", on_wheel)
    root.bind_all("<Button-4>", on_wheel)
    root.bind_all("<Button-5>", on_wheel)

    # ---------- logic ----------
    def current_date():
        text = date_var.get().strip()

        try:
            chosen = date.fromisoformat(text)
        except ValueError:
            messagebox.showwarning(
                "Invalid Date", "Enter the date as YYYY-MM-DD, e.g. 2026-11-24."
            )
            return None

        if chosen > date.today():
            messagebox.showwarning(
                "Future Date", "You cannot mark attendance for a future date."
            )
            return None

        return chosen.isoformat()

    def status_of(subject):
        record = state["index"].get((state["date"], subject))
        return record["Status"] if record else "Not Marked"

    def update_summary(subjects):
        counts = {"Present": 0, "Absent": 0, "No Class": 0, "Not Marked": 0}

        for subject in subjects:
            counts[status_of(subject)] += 1

        summary_var.set(
            f"{state['date']}   |   Present: {counts['Present']}   "
            f"Absent: {counts['Absent']}   No Class: {counts['No Class']}   "
            f"Not marked: {counts['Not Marked']}"
        )

    def paint(subject):
        current = status_of(subject)

        label = status_labels.get(subject)

        if label:
            label.config(text=current, fg=status_colors[current])

        for name, button in status_buttons.get(subject, {}).items():
            if name == current:
                button.config(relief="sunken", text=f"✔ {name}")
            else:
                button.config(relief="flat", text=name)

    def put_status(subject, status):
        chosen = state["date"]
        record = state["index"].get((chosen, subject))

        if record:
            record["Status"] = status
        else:
            record = {
                "Date": chosen,
                "User ID": uid(),
                "Subject": subject,
                "Status": status
            }
            state["records"].append(record)
            state["index"][(chosen, subject)] = record

    def set_status(subject, status):
        put_status(subject, status)
        save_attendance(state["records"])
        paint(subject)
        update_summary(load_subjects(uid()))

    def mark_all(status):
        subjects = load_subjects(uid())

        if not subjects:
            messagebox.showwarning("No Subjects", "Add subjects first.")
            return

        if not messagebox.askyesno(
            "Confirm", f"Mark every subject '{status}' on {state['date']}?"
        ):
            return

        for subject in subjects:
            put_status(subject, status)

        save_attendance(state["records"])

        for subject in subjects:
            paint(subject)

        update_summary(subjects)

    def load_day():
        chosen = current_date()

        if chosen is None:
            return

        state["date"] = chosen
        state["records"] = load_attendance()
        state["index"] = {
            (r["Date"], r["Subject"]): r
            for r in state["records"] if r["User ID"] == uid()
        }

        for widget in rows_frame.winfo_children():
            widget.destroy()

        status_labels.clear()
        status_buttons.clear()

        subjects = load_subjects(uid())

        if not subjects:
            tk.Label(
                rows_frame, text="No subjects yet. Open 'Subjects' and add some first.",
                font=("Arial", 12), bg=WHITE, fg=MUTED
            ).pack(pady=30)
            summary_var.set("")
            return

        header = tk.Frame(rows_frame, bg="#E2E8F0")
        header.pack(fill="x", pady=(0, 4))

        for col, (text, width) in enumerate(
            [("Subject", 28), ("Status", 12), ("Mark attendance", 36)]
        ):
            tk.Label(
                header, text=text, width=width, anchor="w",
                font=("Arial", 10, "bold"), bg="#E2E8F0", fg=TEXT
            ).grid(row=0, column=col, padx=6, pady=6, sticky="w")

        for i, subject in enumerate(subjects):
            row_bg = WHITE if i % 2 == 0 else "#F8FAFC"

            row = tk.Frame(rows_frame, bg=row_bg)
            row.pack(fill="x")

            tk.Label(
                row, text=subject, width=28, anchor="w",
                font=("Arial", 11, "bold"), bg=row_bg, fg=TEXT
            ).grid(row=0, column=0, padx=6, pady=6, sticky="w")

            badge = tk.Label(
                row, text="", width=12, anchor="w",
                font=("Arial", 10, "bold"), bg=row_bg
            )
            badge.grid(row=0, column=1, padx=6, pady=6, sticky="w")
            status_labels[subject] = badge

            button_box = tk.Frame(row, bg=row_bg)
            button_box.grid(row=0, column=2, padx=6, pady=4, sticky="w")

            status_buttons[subject] = {}

            for status, color in (
                ("Present", GREEN), ("Absent", RED), ("No Class", MUTED)
            ):
                button = tk.Button(
                    button_box, text=status,
                    command=lambda s=subject, st=status: set_status(s, st),
                    bg=color, fg=WHITE,
                    activebackground=color, activeforeground=WHITE,
                    font=("Arial", 10, "bold"),
                    width=10, padx=6, pady=5, bd=3,
                    relief="flat", cursor="hand2"
                )
                button.pack(side="left", padx=4)
                status_buttons[subject][status] = button

            paint(subject)

        update_summary(subjects)
        canvas.yview_moveto(0)

    def shift(days):
        chosen = current_date()

        if chosen is None:
            return

        new_day = date.fromisoformat(chosen) + timedelta(days=days)

        if new_day > date.today():
            return

        date_var.set(new_day.isoformat())
        load_day()

    make_button(top, "◀ PREV", lambda: shift(-1), MUTED).pack(side="left", padx=4)
    make_button(top, "NEXT ▶", lambda: shift(1), MUTED).pack(side="left", padx=4)
    make_button(top, "LOAD", load_day).pack(side="left", padx=4)
    make_button(
        top, "TODAY", lambda: (date_var.set(today()), load_day()), PURPLE
    ).pack(side="left", padx=4)

    tk.Label(
        bulk, text="All subjects:",
        font=("Arial", 10, "bold"), bg=BG, fg=MUTED
    ).pack(side="left")

    make_button(bulk, "ALL PRESENT", lambda: mark_all("Present"), GREEN).pack(side="left", padx=4)
    make_button(bulk, "ALL ABSENT", lambda: mark_all("Absent"), RED).pack(side="left", padx=4)
    make_button(bulk, "ALL NO CLASS", lambda: mark_all("No Class"), MUTED).pack(side="left", padx=4)

    date_entry.bind("<Return>", lambda event: load_day())

    load_day()


# =====================================================
# 9. REPORTS, GRAPHS AND ANALYTICS
# =====================================================

def build_charts(parent, subjects, records):
    fig = Figure(figsize=(9, 3.8), dpi=100)
    bars = fig.add_subplot(121)
    trend = fig.add_subplot(122)

    # Left: attendance % per subject
    if subjects and records:
        names, percents, bar_colors = [], [], []

        for subject in subjects:
            _, _, total, pct = get_subject_stats(uid(), subject, records)
            names.append(subject if len(subject) <= 12 else subject[:11] + "…")
            percents.append(pct)
            bar_colors.append(GREEN if pct >= PASS_PERCENT or total == 0 else RED)

        bars.bar(names, percents, color=bar_colors)
        bars.axhline(PASS_PERCENT, linestyle="--", color="#64748B", linewidth=1)
        bars.set_ylim(0, 100)
        bars.set_ylabel("Attendance %")
        bars.set_title("Attendance % per subject", fontsize=10)
        bars.tick_params(axis="x", labelrotation=45, labelsize=8)
    else:
        bars.text(0.5, 0.5, "No attendance data yet", ha="center", va="center")
        bars.set_axis_off()

    # Right: daily present rate (last 14 recorded days)
    daily = {}

    for r in records:
        day = daily.setdefault(r["Date"], [0, 0])
        if r["Status"] == "Present":
            day[0] += 1
        elif r["Status"] == "Absent":
            day[1] += 1

    days = [d for d in sorted(daily) if sum(daily[d]) > 0][-14:]

    if days:
        rates = [round(daily[d][0] / sum(daily[d]) * 100, 1) for d in days]
        trend.plot([d[5:] for d in days], rates, marker="o", color=BLUE)
        trend.set_ylim(0, 100)
        trend.set_ylabel("Present %")
        trend.set_title("Daily attendance rate", fontsize=10)
        trend.tick_params(axis="x", labelrotation=45, labelsize=8)
    else:
        trend.text(0.5, 0.5, "No attendance data yet", ha="center", va="center")
        trend.set_axis_off()

    fig.tight_layout()

    canvas = FigureCanvasTkAgg(fig, master=parent)
    canvas.draw()
    canvas.get_tk_widget().pack(fill="both", expand=True)


def show_reports():
    setup_layout()
    heading("Reports & Analytics", "Subject-wise attendance and how many classes you can skip.")

    subjects_count, present, absent = get_today_stats(uid())
    _, _, _, overall_pct = get_overall_stats(uid())

    stat_cards(content, [
        ("MY SUBJECTS", subjects_count, BLUE),
        ("PRESENT TODAY", present, GREEN),
        ("ABSENT TODAY", absent, RED),
        ("OVERALL", f"{overall_pct}%", PURPLE)
    ], big=22, pad=12)

    buttons = tk.Frame(content, bg=BG)
    buttons.pack(side="bottom", fill="x", pady=8)

    notebook = ttk.Notebook(content)
    notebook.pack(fill="both", expand=True, pady=10)

    table_tab = tk.Frame(notebook, bg=WHITE, padx=10, pady=10)
    chart_tab = tk.Frame(notebook, bg=WHITE, padx=10, pady=10)

    notebook.add(table_tab, text="  Subject Performance  ")
    notebook.add(chart_tab, text="  Graphs  ")

    columns = (
        "Subject", "Present", "Absent",
        "Classes Held", "Attendance %", f"To stay at {PASS_PERCENT}%"
    )

    table_frame, tree = make_table(table_tab, columns, 7)
    table_frame.pack(fill="both", expand=True)

    def fill_performance(low_only=False):
        for item in tree.get_children():
            tree.delete(item)

        records = load_attendance()

        for subject in load_subjects(uid()):
            p, a, total, pct = get_subject_stats(uid(), subject, records)

            if low_only and (total == 0 or pct >= PASS_PERCENT):
                continue

            tree.insert(
                "", "end",
                values=(subject, p, a, total, f"{pct}%", plan_text(p, total))
            )

    make_button(
        buttons, "SHOW ALL",
        lambda: fill_performance(False), MUTED
    ).pack(side="left", padx=4)

    make_button(
        buttons, f"BELOW {PASS_PERCENT}%",
        lambda: fill_performance(True), RED
    ).pack(side="left", padx=4)

    make_button(
        buttons, "SUBJECT PDF", export_subject_pdf, PURPLE
    ).pack(side="left", padx=4)

    make_button(
        buttons, "FULL REPORT PDF", export_full_pdf, GREEN
    ).pack(side="left", padx=4)

    make_button(buttons, "REFRESH", show_reports).pack(side="right", padx=4)

    fill_performance()
    build_charts(chart_tab, load_subjects(uid()), my_records(uid()))


# =====================================================
# 10. PDF REPORT GENERATION
# =====================================================

def pdf_header(title):
    styles = getSampleStyleSheet()
    return [
        Paragraph(APP_NAME, styles["Title"]),
        Paragraph(title, styles["Heading2"]),
        Paragraph(
            f"Name: {current_user['Name']}   |   ID: {current_user['User ID']}",
            styles["Normal"]
        ),
        Paragraph(f"Generated on: {today()}", styles["Normal"]),
        Spacer(1, 18)
    ]


def build_subject_pdf(subject, path):
    records = load_attendance()
    p, a, total, pct = get_subject_stats(uid(), subject, records)

    story = pdf_header(f"Subject Attendance Report - {subject}")

    details = [
        ["Subject", subject],
        ["Present", str(p)],
        ["Absent", str(a)],
        ["Classes Held", str(total)],
        ["Attendance Percentage", f"{pct}%"],
        [f"To stay at {PASS_PERCENT}%", plan_text(p, total)]
    ]

    table = Table(details, colWidths=[180, 280])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.lightgrey),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("PADDING", (0, 0), (-1, -1), 9),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE")
    ]))

    story.append(table)
    story.append(Spacer(1, 20))

    history = sorted(
        (r for r in my_records(uid(), records) if r["Subject"] == subject),
        key=lambda r: r["Date"],
        reverse=True
    )

    if history:
        data = [["Date", "Status"]] + [[r["Date"], r["Status"]] for r in history]

        hist_table = Table(data, repeatRows=1, colWidths=[180, 280])
        hist_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(NAVY)),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
                colors.white, colors.HexColor(BG)
            ]),
            ("PADDING", (0, 0), (-1, -1), 6)
        ]))

        story.append(Paragraph("Attendance History", getSampleStyleSheet()["Heading3"]))
        story.append(hist_table)

    SimpleDocTemplate(path, pagesize=A4).build(story)


def export_subject_pdf():
    subjects = load_subjects(uid())

    if not subjects:
        messagebox.showwarning("No Subjects", "Add subjects first.")
        return

    window = tk.Toplevel(root)
    window.title("Generate Subject Report")
    window.geometry("430x220")
    window.configure(bg=BG)

    tk.Label(
        window, text="Select a subject",
        font=("Arial", 14, "bold"), bg=BG
    ).pack(pady=20)

    selected = tk.StringVar(value=subjects[0])

    ttk.Combobox(
        window, textvariable=selected, values=subjects,
        state="readonly", width=35
    ).pack(pady=8)

    def generate():
        subject = selected.get()
        safe_name = "".join(c if c.isalnum() else "_" for c in subject)

        path = filedialog.asksaveasfilename(
            parent=window,
            initialdir=str(REPORT_DIR),
            initialfile=f"{safe_name}_Report.pdf",
            defaultextension=".pdf",
            filetypes=[("PDF files", "*.pdf")]
        )

        if not path:
            return

        try:
            build_subject_pdf(subject, path)
            messagebox.showinfo(
                "PDF Generated", f"Subject report saved:\n{path}", parent=window
            )
            window.destroy()
        except Exception as error:
            messagebox.showerror("PDF Error", str(error), parent=window)

    make_button(window, "GENERATE PDF", generate).pack(pady=18)


def export_full_pdf():
    subjects = load_subjects(uid())

    if not subjects:
        messagebox.showwarning("No Subjects", "Add subjects first.")
        return

    path = filedialog.asksaveasfilename(
        initialdir=str(REPORT_DIR),
        initialfile="Full_Attendance_Report.pdf",
        defaultextension=".pdf",
        filetypes=[("PDF files", "*.pdf")]
    )

    if not path:
        return

    story = pdf_header("Complete Subject Attendance Report")
    records = load_attendance()

    data = [[
        "Subject", "Present", "Absent",
        "Held", "Attendance %", f"To stay at {PASS_PERCENT}%"
    ]]

    for subject in subjects:
        p, a, total, pct = get_subject_stats(uid(), subject, records)
        data.append([
            subject, str(p), str(a), str(total), f"{pct}%", plan_text(p, total)
        ])

    table = Table(
        data, repeatRows=1,
        colWidths=[130, 50, 50, 45, 80, 110]
    )

    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(NAVY)),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
            colors.white, colors.HexColor(BG)
        ]),
        ("PADDING", (0, 0), (-1, -1), 7),
        ("FONTSIZE", (0, 0), (-1, -1), 8)
    ]))

    story.append(table)

    try:
        SimpleDocTemplate(path, pagesize=A4).build(story)
        messagebox.showinfo("PDF Generated", f"Full report saved:\n{path}")
    except Exception as error:
        messagebox.showerror("PDF Error", str(error))


# =====================================================
# 11. SETTINGS
# =====================================================

def show_settings():
    setup_layout()
    heading("Settings", "Manage your account.")

    password_panel = tk.Frame(content, bg=WHITE, padx=25, pady=25)
    password_panel.pack(fill="x", pady=10)

    tk.Label(
        password_panel,
        text="Change Password",
        font=("Arial", 16, "bold"),
        bg=WHITE, fg=TEXT
    ).pack(anchor="w", pady=(0, 18))

    entries = []

    for label in ["Current Password", "New Password", "Confirm New Password"]:
        tk.Label(
            password_panel, text=label,
            font=("Arial", 10, "bold"), bg=WHITE, fg=TEXT
        ).pack(anchor="w", pady=(8, 4))

        entry = tk.Entry(
            password_panel, show="*", font=("Arial", 11), width=35
        )
        entry.pack(anchor="w", ipady=6)
        entries.append(entry)

    def update_password():
        old, new, confirm = [entry.get() for entry in entries]

        if not old or not new or not confirm:
            messagebox.showwarning("Missing Data", "Fill in all password fields.")
            return

        if len(new) < MIN_PASSWORD_LENGTH:
            messagebox.showwarning(
                "Weak Password",
                f"Use at least {MIN_PASSWORD_LENGTH} characters."
            )
            return

        if new != confirm:
            messagebox.showerror(
                "Password Mismatch",
                "New password and confirmation do not match."
            )
            return

        if not change_user_password(uid(), old, new):
            messagebox.showerror(
                "Incorrect Password", "Your current password is incorrect."
            )
            return

        for entry in entries:
            entry.delete(0, tk.END)

        messagebox.showinfo("Success", "Password updated successfully.")

    make_button(
        password_panel, "UPDATE PASSWORD", update_password
    ).pack(anchor="w", pady=20)

    about = tk.Frame(content, bg=WHITE, padx=25, pady=25)
    about.pack(fill="x", pady=10)

    tk.Label(
        about,
        text=f"About {APP_NAME}",
        font=("Arial", 16, "bold"),
        bg=WHITE, fg=TEXT
    ).pack(anchor="w", pady=(0, 12))

    tk.Label(
        about,
        text=(
            "A multi-user subject attendance tracker. Every person creates their own\n"
            "account and their own subjects, and sees only their own data.\n\n"
            "Technologies used:\n"
            "• Python\n"
            "• Tkinter GUI\n"
            "• CSV data storage\n"
            "• Matplotlib analytics\n"
            "• ReportLab PDF generation"
        ),
        justify="left",
        font=("Arial", 11), bg=WHITE, fg=MUTED
    ).pack(anchor="w")


# =====================================================
# 12. LOGIN AND CREATE ACCOUNT
# =====================================================

def auth_card(title, subtitle):
    clear_content()

    root.title(f"{APP_NAME} - {title}")
    root.geometry("900x640")
    root.configure(bg="#0F172A")

    frame = tk.Frame(root, bg=WHITE, padx=55, pady=35)
    frame.place(relx=0.5, rely=0.5, anchor="center")

    tk.Label(
        frame, text=APP_NAME,
        font=("Arial", 24, "bold"), bg=WHITE, fg=TEXT
    ).pack(pady=(0, 6))

    tk.Label(
        frame, text=subtitle,
        font=("Arial", 9, "bold"), bg=WHITE, fg=MUTED
    ).pack(pady=(0, 20))

    return frame


def labelled_entry(frame, label, show=""):
    tk.Label(
        frame, text=label,
        font=("Arial", 11, "bold"), bg=WHITE, fg=TEXT
    ).pack(anchor="w")

    entry = tk.Entry(frame, font=("Arial", 13), width=30, show=show)
    entry.pack(pady=(6, 14), ipady=6)

    return entry


def show_login():
    frame = auth_card("Login", "LOG IN TO TRACK YOUR SUBJECTS")

    id_entry = labelled_entry(frame, "User ID")
    password_entry = labelled_entry(frame, "Password", show="*")

    def do_login():
        global current_user

        user = find_user(id_entry.get())

        if user and verify_password(password_entry.get(), user["Password Hash"]):
            current_user = {"User ID": user["User ID"], "Name": user["Name"]}
            show_dashboard()
        else:
            messagebox.showerror("Login Failed", "Incorrect User ID or password.")

    make_button(frame, "LOGIN", do_login).pack(fill="x", pady=(6, 0))

    tk.Label(
        frame, text="New here?",
        font=("Arial", 10), bg=WHITE, fg=MUTED
    ).pack(pady=(18, 4))

    make_button(frame, "CREATE ACCOUNT", show_register, PURPLE).pack(fill="x")

    root.bind("<Return>", lambda event: do_login())
    id_entry.focus_set()


def show_register():
    frame = auth_card("Create Account", "CREATE YOUR OWN ID AND PASSWORD")

    name_entry = labelled_entry(frame, "Full Name")
    id_entry = labelled_entry(frame, "Choose a User ID")
    password_entry = labelled_entry(frame, f"Password (min {MIN_PASSWORD_LENGTH} characters)", show="*")
    confirm_entry = labelled_entry(frame, "Confirm Password", show="*")

    def do_register():
        global current_user

        name = " ".join(name_entry.get().split())
        user_id = clean_id(id_entry.get())
        password = password_entry.get()
        confirm = confirm_entry.get()

        if not name or not user_id or not password:
            messagebox.showwarning("Missing Data", "Fill in all fields.")
            return

        if " " in user_id or len(user_id) < 3:
            messagebox.showwarning(
                "Invalid ID", "User ID must be 3+ characters with no spaces."
            )
            return

        if find_user(user_id):
            messagebox.showerror("ID Taken", "This User ID already exists. Choose another.")
            return

        if len(password) < MIN_PASSWORD_LENGTH:
            messagebox.showwarning(
                "Weak Password",
                f"Use at least {MIN_PASSWORD_LENGTH} characters."
            )
            return

        if password != confirm:
            messagebox.showerror("Password Mismatch", "Passwords do not match.")
            return

        register_user(user_id, name, password)
        current_user = {"User ID": user_id, "Name": name}

        messagebox.showinfo(
            "Account Created",
            f"Welcome, {name}!\nYour User ID is: {user_id}\n\nAdd your subjects to get started."
        )
        show_subjects()

    make_button(frame, "CREATE ACCOUNT", do_register).pack(fill="x", pady=(6, 0))

    tk.Label(
        frame, text="Already have an account?",
        font=("Arial", 10), bg=WHITE, fg=MUTED
    ).pack(pady=(16, 4))

    make_button(frame, "BACK TO LOGIN", show_login, MUTED).pack(fill="x")

    root.bind("<Return>", lambda event: do_register())
    name_entry.focus_set()


# =====================================================
# 13. START APPLICATION
# =====================================================

create_files()
show_login()
root.mainloop()