from django.apps import AppConfig


class QuotesConfig(AppConfig):
    name = "sara.modules.quotes"
    label = "quotes"
    verbose_name = "Quote Builder"
    sara_module = {
        "name": "Quote Builder",
        "menu": [],  # Quote Builder screens come in stage 4c; no menu entry points at /admin/ until then
        "help_pages": ["quote-builder"],
        "report_providers": [],
        "exception_providers": [],
    }
