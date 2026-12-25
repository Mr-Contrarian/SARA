"""Events published by Rate Card and Labour Card."""
from django.dispatch import Signal

# Sent with: rate_line_id, contract_id, deleted (bool)
rate_line_changed = Signal()

EVENTS = {"rate_line_changed": rate_line_changed}


def publish_saved(sender, instance, raw=False, **kwargs):
    if not raw:
        rate_line_changed.send(sender=None, rate_line_id=instance.pk, contract_id=instance.contract_id, deleted=False)


def publish_deleted(sender, instance, **kwargs):
    rate_line_changed.send(sender=None, rate_line_id=instance.pk, contract_id=instance.contract_id, deleted=True)
