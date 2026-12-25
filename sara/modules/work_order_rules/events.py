"""Events published by Work Order Rules."""
from django.dispatch import Signal

# Sent with: rule_id, site_id, class_group_id, frequency_id, deleted (bool)
rule_changed = Signal()

EVENTS = {"rule_changed": rule_changed}


def _send(instance, deleted):
    rule_changed.send(
        sender=None, rule_id=instance.pk, site_id=instance.site_id, class_group_id=instance.class_group_id,
        frequency_id=instance.frequency_id, deleted=deleted,
    )


def publish_saved(sender, instance, raw=False, **kwargs):
    if not raw:
        _send(instance, False)


def publish_deleted(sender, instance, **kwargs):
    _send(instance, True)
