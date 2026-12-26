from django.apps import AppConfig


class QuotesConfig(AppConfig):
    name = "sara.modules.quotes"
    label = "quotes"
    verbose_name = "Quote Builder"
    sara_module = {
        "name": "Quote Builder",
        "menu": [
            {"section": "quotes", "label": "Quotes", "url": "admin:quotes_quote_changelist", "perm": "quotes.view_quote"},
        ],
        "help_pages": ["quote-builder"],
        "report_providers": [],
        "exception_providers": [],
    }
