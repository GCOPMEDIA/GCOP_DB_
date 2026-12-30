from django.apps import AppConfig


class GcopConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'GCOP_'
    verbose_name = 'Church records'

    def ready(self):
        from . import branch_groups  # noqa: F401  (makes each branch's groups)
