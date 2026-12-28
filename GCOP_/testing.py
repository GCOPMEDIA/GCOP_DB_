"""Test runner. Builds an empty test database, separate from your real one."""
from django.apps import apps
from django.conf import settings
from django.db import connection
from django.test.runner import DiscoverRunner

# Tables that were made outside Django, so Django doesn't normally create them
OTHER_TABLES = [
    "AttendanceMercyTemple", "Branches", "ChurchPositions", "Groups", "Joinedgroups", "Relations",
]


class LocalTestRunner(DiscoverRunner):
    def setup_databases(self, **kwargs):
        host = connection.settings_dict["HOST"]
        if host not in ("localhost", "127.0.0.1"):
            raise SystemExit(f"Tests only run against a database on this computer, not {host}.")
        settings.MIGRATION_MODULES = {**settings.MIGRATION_MODULES, "GCOP_": None}
        for name in OTHER_TABLES:
            apps.get_model("GCOP_", name)._meta.managed = True
        return super().setup_databases(**kwargs)
