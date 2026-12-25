from django.apps import AppConfig


class WorkOrderRulesConfig(AppConfig):
    name = "sara.modules.work_order_rules"
    label = "work_order_rules"
    verbose_name = "Work Order Rules"
    sara_module = {
        "name": "Work Order Rules",
        "menu": [("Work order rules", "admin:work_order_rules_workorderrule_changelist")],
        "help_pages": ["work-order-rules"],
        "report_providers": [],
        "exception_providers": [],
    }

    def ready(self):
        from django.db.models.signals import post_delete, post_save

        from . import events

        post_save.connect(events.publish_saved, sender="work_order_rules.WorkOrderRule", dispatch_uid="wo_rule_saved")
        post_delete.connect(events.publish_deleted, sender="work_order_rules.WorkOrderRule", dispatch_uid="wo_rule_deleted")
