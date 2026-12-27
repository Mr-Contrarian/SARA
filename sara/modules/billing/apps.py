from django.apps import AppConfig


class BillingConfig(AppConfig):
    name = "sara.modules.billing"
    label = "billing"
    verbose_name = "Billing"
    sara_module = {
        "name": "Billing",
        "menu": [],
        "help_pages": ["billing"],
        "report_providers": [],
        "exception_providers": [],
    }

    def ready(self):
        from sara.modules.returns.events import return_approved, round_approved

        from . import receivers

        return_approved.connect(receivers.on_return_approved, dispatch_uid="billing_return_approved")
        round_approved.connect(receivers.on_round_approved, dispatch_uid="billing_round_approved")
