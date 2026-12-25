from django.apps import AppConfig


class ReturnsConfig(AppConfig):
    name = "sara.modules.returns"
    label = "returns"
    verbose_name = "Return Review"
    sara_module = {
        "name": "Return Review",
        "menu": [("Returns", "admin:returns_return_changelist"), ("Round results", "admin:returns_roundresult_changelist")],
        "help_pages": ["return-review"],
        "report_providers": [],
        "exception_providers": [],
    }
