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
            {"section": "setup", "label": "Import task lists", "url": "reference_import:task_lists",
             "perm": "class_library.add_tasklist"},
            {"section": "setup", "label": "Import a rate card", "url": "reference_import:rate_card",
             "perm": "pricing.add_rateline"},
            {"section": "setup", "label": "Import client asset IDs", "url": "reference_import:asset_ids",
             "perm": "core.change_asset"},
        ],
        "help_pages": ["reference-import"],
        "report_providers": [],
        "exception_providers": [],
        "package_providers": ["sara.modules.reference_import.package_sections.ReferenceMappings"],
    }
