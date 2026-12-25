from django.apps import AppConfig


class PricingConfig(AppConfig):
    name = "sara.modules.pricing"
    label = "pricing"
    verbose_name = "Rate Card and Labour Card"
    sara_module = {
        "name": "Rate Card and Labour Card",
        "menu": [("Rate lines", "admin:pricing_rateline_changelist"), ("Labour classes", "admin:pricing_labourclass_changelist"), ("Labour roles", "admin:pricing_labourrole_changelist"), ("Work types", "admin:pricing_worktype_changelist"), ("Contract labour rates", "admin:pricing_contractlabourrate_changelist")],
        "help_pages": ["rate-card", "labour-card"],
        "report_providers": [],
        "exception_providers": [],
    }

    def ready(self):
        from django.db.models.signals import post_delete, post_save

        from . import events

        post_save.connect(events.publish_saved, sender="pricing.RateLine", dispatch_uid="pricing_rate_saved")
        post_delete.connect(events.publish_deleted, sender="pricing.RateLine", dispatch_uid="pricing_rate_deleted")
