from django.apps import AppConfig


class RegisterImportConfig(AppConfig):
    name = "sara.modules.register_import"
    label = "register_import"
    verbose_name = "Register import"
    sara_module = {
        "name": "Register import",
        "menu": [
            {"section": "setup", "label": "Import register", "url": "register_import:list",
             "perm": "register_import.change_importrun"},
            {"section": "setup", "label": "Outstanding from import", "url": "register_import:outstanding",
             "perm": "register_import.change_importrun"},
        ],
        "needs_you": ["sara.modules.register_import.needs.waiting"],
        "help_pages": ["import-register"],
        "report_providers": [],
        "exception_providers": [],
        "package_providers": ["sara.modules.register_import.package_sections.RegisterMappings"],
    }
