from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "sara.core"
    label = "core"
    verbose_name = "SARA core"

    def ready(self):
        from . import audit, checks, signals  # noqa: F401  (connects receivers, registers checks)

        audit.connect()
        signals.connect()
