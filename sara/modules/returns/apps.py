from django.apps import AppConfig


class ReturnsConfig(AppConfig):
    name = "sara.modules.returns"
    label = "returns"
    verbose_name = "Return Review"
    sara_module = {
        "name": "Return Review",
        "menu": [
            {"section": "returns", "label": "Returns", "url": "returns:return_list", "perm": "returns.view_return"},
        ],
        "needs_you": ["sara.modules.returns.needs.waiting"],
        "help_pages": ["return-review"],
        "report_providers": [],
        "exception_providers": [],
        "asset_history": ["sara.modules.returns.api.asset_history"],
    }
