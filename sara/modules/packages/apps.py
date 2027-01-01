from django.apps import AppConfig


class PackagesConfig(AppConfig):
    name = "sara.modules.packages"
    label = "packages"
    verbose_name = "Setup packages"
    sara_module = {
        "name": "Setup packages",
        "menu": [
            {"section": "setup", "label": "Export package", "url": "packages:export", "perm": "core.change_field"},
            {"section": "contracts", "label": "Export client setup", "url": "packages:export_client",
             "perm": "core.change_field"},
            {"section": "setup", "label": "Import package", "url": "packages:import", "perm": "core.change_field"},
        ],
        "help_pages": ["packages"],
        "report_providers": [],
        "exception_providers": [],
    }
