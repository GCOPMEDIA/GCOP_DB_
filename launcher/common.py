"""Paths and small helpers shared by the launcher, the server and the backup."""
import json
import os
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

from dotenv import dotenv_values

PROJECT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT / ".env.local"
DATA = Path(os.environ["LOCALAPPDATA"]) / "GCOP"
LOGS = DATA / "logs"
CONFIG = DATA / "config.json"
CLOUDFLARED = DATA / "cloudflared.exe"
BACKUPS = Path.home() / "Documents" / "GCOP Backups"
PYTHON = PROJECT / "venv" / "Scripts" / "python.exe"
PYTHONW = PROJECT / "venv" / "Scripts" / "pythonw.exe"

HOST, PORT = "127.0.0.1", 8765
LOCAL_URL = f"http://localhost:{PORT}/"
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
NO_WINDOW = 0x08000000


class SetupError(Exception):
    """A problem worded for the person using the launcher."""


def database():
    """Connection details of the central database. Never falls back to the online one."""
    url = os.environ.get("GCOP_DATABASE_URL") or dotenv_values(ENV_FILE).get("DATABASE_URL")
    if not url:
        raise SetupError("The database settings are missing on this PC.")
    parts = urlparse(url)
    if parts.hostname not in LOCAL_HOSTS:
        raise SetupError("The settings point to a database that is not on this PC.")
    return {
        "url": url,
        "host": parts.hostname,
        "port": parts.port or 5432,
        "user": unquote(parts.username or ""),
        "password": unquote(parts.password or ""),
        "dbname": unquote(parts.path.lstrip("/")),
    }


def load_config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def read_domain(address, key):
    """Tidy what was pasted from Cloudflare. Returns (host, tunnel key)."""
    host = re.sub(r"^https?://", "", address.strip().lower()).split("/")[0].rstrip(".")
    if not re.fullmatch(r"([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}", host):
        raise SetupError("Type the web address like this: members.example.org")
    found = re.search(r"eyJ[A-Za-z0-9+/_=-]{40,}", key)  # may be pasted inside a whole command
    if not found:
        raise SetupError("That is not a Cloudflare tunnel key. It is long and starts with eyJ.")
    return host, found.group()


def save_config(**changes):
    DATA.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps({**load_config(), **changes}, indent=2), encoding="utf-8")
