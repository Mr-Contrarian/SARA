from django.apps import AppConfig


class RoundsConfig(AppConfig):
    name = "sara.modules.rounds"
    label = "rounds"
    verbose_name = "Sheet Designer and Round Generator"
    sara_module = {
        "name": "Sheet Designer and Round Generator",
        "menu": [
            {"section": "contracts", "label": "Sheet templates", "url": "admin:rounds_sheettemplate_changelist", "perm": "rounds.view_sheettemplate"},
            {"section": "rounds", "label": "Rounds", "url": "rounds:round_list", "perm": "core.view_round"},
            {"section": "rounds", "label": "Workbook copies", "url": "admin:rounds_workbookcopy_changelist", "perm": "rounds.view_workbookcopy"},
        ],
        "needs_you": [
            "sara.modules.rounds.needs.copies_out",
            "sara.modules.rounds.needs.not_allocated",
        ],
        "help_pages": ["sheet-designer", "round-generator"],
        "report_providers": [],
        "exception_providers": [],
    }

    def ready(self):
        from sara.modules.work_order_rules.api import register_numbers_lock

        from . import api

        register_numbers_lock(api.numbers_locked)  # work order numbers lock once a return is approved
