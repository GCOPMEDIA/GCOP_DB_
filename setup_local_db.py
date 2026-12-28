"""Point this project at your local PostgreSQL. Run: python setup_local_db.py

Asks for the local password, tests it, and writes DATABASE_URL to .env.local
(git-ignored, takes priority over .env). It never changes the database.
"""
import sys
from getpass import getpass
from pathlib import Path
from urllib.parse import quote

import psycopg2

HOST, PORT, USER = "localhost", 5432, "postgres"
ENV_FILE = Path(__file__).resolve().parent / ".env.local"


def main():
    name = input("Database name [railway]: ").strip() or "railway"
    password = getpass(f"Local password for '{USER}' (hidden while typing): ")
    try:
        conn = psycopg2.connect(host=HOST, port=PORT, user=USER, password=password,
                                dbname=name, connect_timeout=8)
    except psycopg2.OperationalError as exc:
        sys.exit(f"Could not connect, nothing was changed:\n{exc}")
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('public.member')")
            if cur.fetchone()[0] is None:
                sys.exit(f"Connected, but '{name}' has no member table. "
                         "The restore did not finish. Nothing was changed.")
            cur.execute("SELECT count(*) FROM public.member")
            members = cur.fetchone()[0]
    finally:
        conn.close()

    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    lines = [line for line in lines if not line.startswith("DATABASE_URL=")]
    url = f"postgresql://{USER}:{quote(password, safe='')}@{HOST}:{PORT}/{quote(name, safe='')}"
    lines.append(f"DATABASE_URL={url}")
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Connected: {members} members found. Saved to {ENV_FILE.name}.")


if __name__ == "__main__":
    main()
