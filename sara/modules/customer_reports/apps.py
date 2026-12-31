from django.apps import AppConfig


class CustomerReportsConfig(AppConfig):
    name = "sara.modules.customer_reports"
    label = "customer_reports"
    verbose_name = "Customer templates"
    sara_module = {
        "name": "Customer templates",
        "menu": [],
        "help_pages": ["customer-templates"],
        "report_providers": [],
        "exception_providers": [],
    }
