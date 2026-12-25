from django.apps import AppConfig


class ReportsConfig(AppConfig):
    name = "sara.modules.reports"
    label = "reports"
    verbose_name = "Reports"
    sara_module = {
        "name": "Reports",
        "menu": [],
        "help_pages": ["reports"],
        "report_providers": [],
        "exception_providers": [],
    }
