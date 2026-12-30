"""Backs up the central database. Run daily by Windows Task Scheduler.

Keeps the newest 30 in Documents\\GCOP Backups and copies each to the second
folder, if one was chosen in the launcher.
"""
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import common

KEEP = 30
PATTERN = "gcop_????-??-??_??????.backup"


def postgres_tool(name):
    root = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "PostgreSQL"
    found = [p for p in root.glob(f"*/bin/{name}.exe") if p.parts[-3].isdigit()]
    if not found:
        raise common.SetupError("PostgreSQL's backup tool was not found on this PC.")
    return max(found, key=lambda p: int(p.parts[-3]))


def run(command, env=None):
    result = subprocess.run(
        [str(c) for c in command], env=env, capture_output=True, text=True, errors="replace",
        stdin=subprocess.DEVNULL, creationflags=common.NO_WINDOW, timeout=1800,
    )
    if result.returncode:
        raise common.SetupError(f"The backup failed: {result.stderr.strip()[-400:]}")
    return result.stdout


def trim(folder):
    for old in sorted(folder.glob(PATTERN))[:-KEEP]:
        old.unlink()


def last_backup(folder=None):
    files = sorted((folder or common.BACKUPS).glob(PATTERN))
    return datetime.fromtimestamp(files[-1].stat().st_mtime) if files else None


def make_backup():
    """Returns (file, warning). The warning is about the second copy only."""
    db = common.database()
    common.BACKUPS.mkdir(parents=True, exist_ok=True)
    target = common.BACKUPS / f"gcop_{datetime.now():%Y-%m-%d_%H%M%S}.backup"
    partial = target.with_suffix(".partial")
    try:
        run([postgres_tool("pg_dump"), "--format=custom", "--no-password",
             "-h", db["host"], "-p", db["port"], "-U", db["user"], "-f", partial, db["dbname"]],
            env={**os.environ, "PGPASSWORD": db["password"]})
        # A backup that can't be read back is not a backup
        if "TABLE DATA public member " not in run([postgres_tool("pg_restore"), "--list", partial]):
            raise common.SetupError("The backup has no member table in it.")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    trim(common.BACKUPS)

    second = common.load_config().get("second_backup_folder")
    if not second:
        return target, "No second copy yet. Choose a USB drive or cloud folder."
    try:
        copy = Path(second) / target.name
        shutil.copy2(target, copy.with_suffix(".partial"))
        copy.with_suffix(".partial").replace(copy)
        trim(Path(second))
    except OSError:
        return target, f"Saved on this PC, but could not copy to {second}."
    return target, ""


def main():
    common.LOGS.mkdir(parents=True, exist_ok=True)
    try:
        path, warning = make_backup()
        message, code = f"OK {path.name} {warning}", 0
    except Exception as exc:
        message, code = f"FAILED {exc}", 1
    with open(common.LOGS / "backup.log", "a", encoding="utf-8") as log:
        log.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {message.strip()}\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
