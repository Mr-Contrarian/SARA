from django.apps import AppConfig


class ReferenceImportConfig(AppConfig):
    name = "sara.modules.reference_import"
    label = "reference_import"
    verbose_name = "Reference sheet import"
    sara_module = {
        "name": "Reference sheet import",
        "menu": [
            {"section": "setup", "label": "Import a classification sheet", "url": "reference_import:classification",
             "perm": "core.change_clientclasscode"},
        ],
        "help_pages": ["reference-import"],
        "report_providers": [],
        "exception_providers": [],
    }
