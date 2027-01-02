from django.apps import AppConfig


class CustomerReportsConfig(AppConfig):
    name = "sara.modules.customer_reports"
    label = "customer_reports"
    verbose_name = "Customer templates"
    sara_module = {
        "name": "Customer templates",
        "menu": [
            {"section": "setup", "label": "Customer templates", "url": "customer_reports:list",
             "perm": "customer_reports.change_customertemplate"},
        ],
        "help_pages": ["customer-templates"],
        "report_providers": [],
        "apis": {"report_layouts": "sara.modules.customer_reports.api"},
        "exception_providers": [],
        "package_providers": ["sara.modules.customer_reports.package_sections.CustomerTemplates"],
    }

    def ready(self):
        from django.db.models.signals import post_save

        from . import receivers

        post_save.connect(receivers.client_created, sender="core.Client", dispatch_uid="customer_reports_client_layouts")
