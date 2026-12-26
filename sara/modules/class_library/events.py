"""Events published by Class Library. Subscribers connect to these signals; the publisher never knows them."""
from django.dispatch import Signal

# Sent with: task_list_id, asset_class_id, frequency_id, site_id (None for a preset), deleted (bool)
task_list_changed = Signal()

EVENTS = {"task_list_changed": task_list_changed}


def publish_saved(sender, instance, raw=False, **kwargs):
    if not raw:
        task_list_changed.send(
            sender=None, task_list_id=instance.pk, asset_class_id=instance.asset_class_id,
            frequency_id=instance.frequency_id, site_id=instance.site_id, deleted=False,
        )


def publish_deleted(sender, instance, **kwargs):
    task_list_changed.send(
        sender=None, task_list_id=instance.pk, asset_class_id=instance.asset_class_id,
        frequency_id=instance.frequency_id, site_id=instance.site_id, deleted=True,
    )
