from django.apps import AppConfig


class PricingConfig(AppConfig):
    name = "sara.modules.pricing"
    label = "pricing"
    verbose_name = "Rate Card and Labour Card"
    sara_module = {
        "name": "Rate Card and Labour Card",
        "menu": [
            {"section": "contracts", "label": "Rate lines", "url": "pricing:rate_lines", "perm": "pricing.view_rateline"},
            {"section": "setup", "label": "Labour classes", "url": "pricing:labour_classes", "perm": "pricing.view_labourclass"},
            {"section": "setup", "label": "Labour roles", "url": "pricing:labour_roles", "perm": "pricing.view_labourrole"},
            {"section": "setup", "label": "Work types", "url": "pricing:work_types", "perm": "pricing.view_worktype"},
            {"section": "contracts", "label": "Contract labour rates", "url": "pricing:contract_labour_rates", "perm": "pricing.view_contractlabourrate"},
        ],
        "help_pages": ["rate-card", "labour-card"],
        "report_providers": [],
        "exception_providers": [],
        "package_providers": [
            "sara.modules.pricing.package_sections.LabourClasses",
            "sara.modules.pricing.package_sections.LabourRoles",
            "sara.modules.pricing.package_sections.WorkTypes",
            "sara.modules.pricing.package_sections.RateLines",
            "sara.modules.pricing.package_sections.ContractLabourRates",
        ],
    }

    def ready(self):
        from django.db.models.signals import post_delete, post_save

        from . import events

        post_save.connect(events.publish_saved, sender="pricing.RateLine", dispatch_uid="pricing_rate_saved")
        post_delete.connect(events.publish_deleted, sender="pricing.RateLine", dispatch_uid="pricing_rate_deleted")
