"""A new client gets its default report layouts (4a8 A4)."""


def client_created(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        from . import api

        api.ensure_default_layouts(instance.pk)
