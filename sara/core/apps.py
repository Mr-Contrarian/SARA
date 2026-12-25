from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "sara.core"
    label = "core"
    verbose_name = "SARA core"

    def ready(self):
        from . import audit, signals  # noqa: F401  (connects receivers)

        audit.connect()
        signals.connect()
