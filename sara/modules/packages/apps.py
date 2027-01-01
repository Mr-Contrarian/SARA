from django.apps import AppConfig


class PackagesConfig(AppConfig):
    name = "sara.modules.packages"
    label = "packages"
    verbose_name = "Setup packages"
    sara_module = {
        "name": "Setup packages",
        "menu": [],
        "help_pages": ["packages"],
        "report_providers": [],
        "exception_providers": [],
    }
