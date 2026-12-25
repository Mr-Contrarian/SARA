from django.apps import AppConfig


class RoundsConfig(AppConfig):
    name = "sara.modules.rounds"
    label = "rounds"
    verbose_name = "Sheet Designer and Round Generator"
    sara_module = {
        "name": "Sheet Designer and Round Generator",
        "menu": [("Rounds", "rounds:round_list"), ("Sheet templates", "admin:rounds_sheettemplate_changelist"), ("Workbook copies", "admin:rounds_workbookcopy_changelist")],
        "help_pages": ["sheet-designer", "round-generator"],
        "report_providers": [],
        "exception_providers": [],
    }
