from django.apps import AppConfig


class QuotesConfig(AppConfig):
    name = "sara.modules.quotes"
    label = "quotes"
    verbose_name = "Quote Builder"
    sara_module = {
        "name": "Quote Builder",
        "menu": [{"section": "quotes", "label": "Quotes", "url": "quotes:quotes", "perm": "quotes.view_quote"}],
        "help_pages": ["quote-builder"],
        "report_providers": [],
        "data_sources": [{"kind": "quote", "build": "sara.modules.quotes.datasource.quote_rows",
                          "list": "sara.modules.quotes.datasource.fillable_quotes",
                          "client": "sara.modules.quotes.datasource.quote_client",
                          "defect_quotes": "sara.modules.quotes.api.defect_quotes"}],
        "exception_providers": [],
    }
