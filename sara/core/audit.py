"""Audit log (spec 2): every create, update and delete of a core or module model writes one AuditEntry.

Many-to-many changes are not audited in stage 1 (only concrete column values are).
"""
import contextlib
import contextvars
import json

from django.apps import apps
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models.signals import post_delete, post_save, pre_save

current_request = contextvars.ContextVar("sara_current_request", default=None)

EXCLUDED = {"core.AuditEntry", "core.HelpTopic"}


def audited_models():
    out = set()
    for model in apps.get_models():
        label = model._meta.label
        in_scope = model._meta.app_label == "core" or model.__module__.startswith("sara.modules.")
        if in_scope and label not in EXCLUDED:
            out.add(model)
    return out


def snapshot(instance):
    data = {}
    for field in instance._meta.concrete_fields:
        data[field.attname] = field.value_from_object(instance)
    return json.loads(json.dumps(data, cls=DjangoJSONEncoder, default=str))  # FileField -> its name


acting = contextvars.ContextVar("sara_acting_user", default=None)


@contextlib.contextmanager
def acting_user(user):
    """Record `user` on audit entries written inside the block (api calls outside a request)."""
    token = acting.set(user)
    try:
        yield
    finally:
        acting.reset(token)


quiet = contextvars.ContextVar("sara_audit_quiet", default=False)


@contextlib.contextmanager
def single_entry():
    """No automatic entries inside the block: the caller writes the one entry that describes the whole action."""
    token = quiet.set(True)
    try:
        yield
    finally:
        quiet.reset(token)


def write_entry(action, instance, before, after):
    """One explicit entry for `instance` (used with `single_entry`)."""
    _write(action, instance, before, after)


def _current_user():
    user = acting.get()
    if user is not None and getattr(user, "is_authenticated", False):
        return user
    request = current_request.get()
    user = getattr(request, "user", None)
    if user is not None and getattr(user, "is_authenticated", False):
        return user
    return None


def _write(action, instance, before, after):
    from .models import AuditEntry

    AuditEntry.objects.create(
        user=_current_user(),
        action=action,
        model=instance._meta.label,
        object_id=str(instance.pk),
        before=before,
        after=after,
    )


def write_created(instances, user=None):
    """Audit entries for instances made with bulk_create (which sends no signals): one `create` entry each, the same
    shape `_post_save` writes. Instances must already have their pk."""
    from .models import AuditEntry

    with acting_user(user):
        who = _current_user()
    AuditEntry.objects.bulk_create(
        [
            AuditEntry(user=who, action="create", model=i._meta.label, object_id=str(i.pk), before=None,
                       after=snapshot(i))
            for i in instances
        ],
        batch_size=500,
    )


def _in_scope(sender):
    if quiet.get():
        return False
    # Historical models inside migrations are different classes and are skipped on purpose.
    return sender in audited_models()


def _pre_save(sender, instance, raw=False, **kwargs):
    if raw or not _in_scope(sender):
        return
    previous = None
    if instance.pk is not None:
        previous = sender._base_manager.filter(pk=instance.pk).first()
    instance._audit_before = snapshot(previous) if previous is not None else None


def _post_save(sender, instance, created, raw=False, **kwargs):
    if raw or not _in_scope(sender):
        return
    before = getattr(instance, "_audit_before", None)
    instance._audit_before = None
    _write("update" if before is not None else "create", instance, before, snapshot(instance))


def _post_delete(sender, instance, **kwargs):
    if not _in_scope(sender):
        return
    _write("delete", instance, snapshot(instance), None)


def connect():
    pre_save.connect(_pre_save, dispatch_uid="sara_audit_pre_save")
    post_save.connect(_post_save, dispatch_uid="sara_audit_post_save")
    post_delete.connect(_post_delete, dispatch_uid="sara_audit_post_delete")
