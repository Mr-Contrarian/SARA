from django.apps import AppConfig


class PricingConfig(AppConfig):
    name = "sara.modules.pricing"
    label = "pricing"
    verbose_name = "Rate Card and Labour Card"
    sara_module = {
        "name": "Rate Card and Labour Card",
        "menu": [
            {"section": "contracts", "label": "Rate lines", "url": "admin:pricing_rateline_changelist", "perm": "pricing.view_rateline"},
            {"section": "setup", "label": "Labour classes", "url": "admin:pricing_labourclass_changelist", "perm": "pricing.view_labourclass"},
            {"section": "setup", "label": "Labour roles", "url": "admin:pricing_labourrole_changelist", "perm": "pricing.view_labourrole"},
            {"section": "setup", "label": "Work types", "url": "admin:pricing_worktype_changelist", "perm": "pricing.view_worktype"},
            {"section": "contracts", "label": "Contract labour rates", "url": "admin:pricing_contractlabourrate_changelist", "perm": "pricing.view_contractlabourrate"},
        ],
        "help_pages": ["rate-card", "labour-card"],
        "report_providers": [],
        "exception_providers": [
            {"kind": "unpriced", "actions": ["accept", "skip_row"],
             "check": "sara.modules.pricing.exceptions.unpriced"},
        ],
    }

    def ready(self):
        from django.db.models.signals import post_delete, post_save

        from . import events

        post_save.connect(events.publish_saved, sender="pricing.RateLine", dispatch_uid="pricing_rate_saved")
        post_delete.connect(events.publish_deleted, sender="pricing.RateLine", dispatch_uid="pricing_rate_deleted")
