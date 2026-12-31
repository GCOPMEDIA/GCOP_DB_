"""Keeps the log files, and reads them for the launcher's Logs window."""
import logging
import logging.handlers
import os
from datetime import datetime

import common

LIMIT, OLDER = 1_000_000, 3  # each log keeps this many bytes, plus this many older files
SHOWN = 1000  # lines in the window

# (name on the button, file, what is in it)
KINDS = (
    ("Visits", "visits.log", "Who opened which page, and who logged in or out."),
    ("Activity", "activity.log", "What the launcher did: starts, stops, sharing and backups."),
    ("App problems", "app.log", "Errors and blocked pages while people used the app."),
    ("App start", "start.log", "Messages from each time the app started. Often empty."),
    ("Public link", "link.log", "Messages from the sharing tool."),
    ("Daily backup", "backup.log", "The result of each automatic backup."),
)

activity = logging.getLogger("gcop.activity")


def keep(log, name):
    """Save what this logger notes in a file of its own."""
    common.LOGS.mkdir(parents=True, exist_ok=True)
    keeper = logging.handlers.RotatingFileHandler(
        common.LOGS / name, maxBytes=LIMIT, backupCount=OLDER, encoding="utf-8")
    keeper.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    log.addHandler(keeper)
    log.setLevel(logging.INFO)
    log.propagate = False


def open_log(name):
    """Open a log to add to its end, so a restart never wipes what went wrong before."""
    common.LOGS.mkdir(parents=True, exist_ok=True)
    path = common.LOGS / name
    try:
        if path.exists() and path.stat().st_size > LIMIT:
            for number in range(OLDER - 1, 0, -1):
                older = path.with_name(f"{name}.{number}")
                if older.exists():
                    os.replace(older, path.with_name(f"{name}.{number + 1}"))
            os.replace(path, path.with_name(f"{name}.1"))
    except OSError:
        pass  # still in use: keep adding to it
    log = open(path, "a", encoding="utf-8")
    log.write(f"--- {datetime.now():%Y-%m-%d %H:%M:%S} ---\n")
    log.flush()
    return log


def newest(name):
    """The last lines of a log, oldest first."""
    try:
        with open(common.LOGS / name, "rb") as log:
            size = log.seek(0, os.SEEK_END)
            log.seek(max(0, size - 300_000))
            lines = log.read().decode("utf-8", "replace").splitlines()
    except FileNotFoundError:
        return ""
    return "\n".join(lines[1 if size > 300_000 else 0:][-SHOWN:])


def save_copy(target):
    """Everything that is kept, in one text file."""
    with open(target, "w", encoding="utf-8-sig") as copy:
        copy.write(f"GCOP logs saved {datetime.now():%Y-%m-%d %H:%M:%S}\n")
        for title, name, about in KINDS:
            copy.write(f"\n\n===== {title}: {about} =====\n")
            for part in [f"{name}.{n}" for n in range(OLDER, 0, -1)] + [name]:
                path = common.LOGS / part
                if path.exists():
                    copy.write(path.read_text(encoding="utf-8", errors="replace"))
