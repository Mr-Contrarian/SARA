from django.apps import AppConfig


class CompletedImportConfig(AppConfig):
    name = "sara.modules.completed_import"
    label = "completed_import"
    verbose_name = "Completed workbook import"
    sara_module = {
        "name": "Completed workbook import",
        "menu": [],
        "help_pages": ["completed-import"],
        "report_providers": [],
        "exception_providers": [],
        "package_providers": ["sara.modules.completed_import.package_sections.CompletedMappings"],
    }
