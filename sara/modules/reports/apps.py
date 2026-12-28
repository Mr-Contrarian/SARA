from django.apps import AppConfig


class ReportsConfig(AppConfig):
    name = "sara.modules.reports"
    label = "reports"
    verbose_name = "Reports"
    sara_module = {
        "name": "Reports",
        "menu": [],
        "help_pages": ["reports"],
        "report_providers": [
            {"key": "asset_register", "title": "Asset Register", "url": "reports:asset_register",
             "perm": "core.view_asset", "available": "sara.modules.reports.api.provider_available",
             "needs": {"core": ["asset_class"], "roles": []}},
            {"key": "assurance", "title": "Assurance Report", "url": "reports:assurance",
             "perm": "returns.view_roundresult", "available": "sara.modules.reports.api.provider_available",
             "needs": {"core": ["result", "tech_initials", "date_serviced"], "roles": []}},
            {"key": "defects", "title": "Defect Report", "url": "reports:defects",
             "perm": "core.view_defect", "available": "sara.modules.reports.api.provider_available",
             "needs": {"core": ["defect_description", "defect_severity"], "roles": []}},
            {"key": "billing", "title": "Billing Report", "url": "reports:billing",
             "perm": "billing.view_billingline", "available": "sara.modules.reports.api.provider_available",
             "needs": {"core": ["asset_class", "rate_variant"], "roles": []}},
        ],
        "exception_providers": [],
    }
