from django.apps import AppConfig


class ReturnsConfig(AppConfig):
    name = "sara.modules.returns"
    label = "returns"
    verbose_name = "Return Review"
    sara_module = {
        "name": "Return Review",
        "menu": [
            {"section": "returns", "label": "Returns", "url": "admin:returns_return_changelist", "perm": "returns.view_return"},
            {"section": "returns", "label": "Round results", "url": "admin:returns_roundresult_changelist", "perm": "returns.view_roundresult"},
        ],
        "help_pages": ["return-review"],
        "report_providers": [],
        "exception_providers": [],
    }
