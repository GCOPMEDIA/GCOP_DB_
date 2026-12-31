"""Runs the app for real use (not Django's test server). Started by launcher.pyw.

Listens on this PC only; other people come in through the public link.
The launcher sends the public address on standard input, one per line.
The number of people online goes back on standard output, as "ONLINE 3".
"""
import logging
import logging.handlers
import os
import sys
import threading
import time

import common
import logs

NOT_READY = {"settings": 2, "database": 3, "migrations": 4}


def accept_public_hosts():
    from django.conf import settings

    fixed = list(settings.ALLOWED_HOSTS)
    for line in sys.stdin:
        host = line.strip()
        settings.ALLOWED_HOSTS = fixed + ([host] if host else [])


def report_online():
    from GCOP_.online import people_online

    while True:
        try:
            os.write(1, b"ONLINE %d\n" % len(people_online()))
        except OSError:
            return  # nobody is listening
        time.sleep(5)


def main():
    try:
        db = common.database()
    except common.SetupError as exc:
        print(exc, file=sys.stderr)
        return NOT_READY["settings"]

    os.chdir(common.PROJECT)
    sys.path.insert(0, str(common.PROJECT))
    os.environ.update(
        DATABASE_URL=db["url"], DJANGO_DEBUG="False", DJANGO_SETTINGS_MODULE="GCOP_DB_.settings"
    )
    if not (os.environ.get("DJANGO_SECRET_KEY")
            or common.dotenv_values(common.ENV_FILE).get("DJANGO_SECRET_KEY")):
        print("DJANGO_SECRET_KEY is missing: run launcher/install.py", file=sys.stderr)
        return NOT_READY["settings"]

    from GCOP_DB_.wsgi import application
    from django.db import OperationalError, connection
    from django.db.migrations.executor import MigrationExecutor
    from waitress import serve

    common.LOGS.mkdir(parents=True, exist_ok=True)
    log = logging.handlers.RotatingFileHandler(
        common.LOGS / "app.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    log.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    log.setLevel(logging.WARNING)
    logging.getLogger().addHandler(log)
    logs.keep(logging.getLogger("gcop.visits"), "visits.log")  # see GCOP_/visits.py

    try:
        executor = MigrationExecutor(connection)
        pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
    except OperationalError as exc:
        print(exc, file=sys.stderr)
        return NOT_READY["database"]
    finally:
        connection.close()
    if pending:
        print("Pending:", [str(m) for m, _ in pending], file=sys.stderr)
        return NOT_READY["migrations"]

    threading.Thread(target=accept_public_hosts, daemon=True).start()
    threading.Thread(target=report_online, daemon=True).start()
    serve(
        application, host=common.HOST, port=common.PORT, threads=8, ident=None,
        # The tunnel says whether the visitor used https
        trusted_proxy="127.0.0.1", trusted_proxy_headers={"x-forwarded-proto"},
        clear_untrusted_proxy_headers=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
