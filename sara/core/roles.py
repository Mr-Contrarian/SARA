"""Roles (spec 2, stage 3a brief section 2): three groups, kept in step by sync_roles()."""
from functools import wraps

from django.apps import apps
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied

ROLE_GROUPS = ("Admin", "Coordinator", "Viewer")
AUDIT = "auditentry"
# Models only an Admin may add, change or delete (spec 2: class tree, field library, value lists).
ADMIN_ONLY = {
    "classgroup", "assetclass", "field", "valuelistgroup", "valuelist", "valuelistitem",
    "auditentry", "helptopic", "userprofile", "companydetails",
}
# Models nobody edits through add/change/delete, not even an Admin.
READ_ONLY = {"auditentry", "helptopic", "billingline", "templatefill"}
# Models whose view permission the Viewer role does not get (brief 13.3).
NOT_FOR_VIEWER = {"billingline"}
AUTH_PERMS = ("view_user", "add_user", "change_user", "view_group")


def sara_models():
    """(app label, model name) of every model whose app is core or lives under sara.modules."""
    return {
        (m._meta.app_label, m._meta.model_name)
        for m in apps.get_models()
        if m._meta.app_label == "core" or m.__module__.startswith("sara.modules.")
    }


def wanted_permissions():
    """{group name: set of Permission ids}, computed from the models and the rules of brief section 2."""
    models = sara_models()
    perms = Permission.objects.filter(
        content_type__app_label__in={a for a, _ in models}
    ).select_related("content_type")
    viewer, coordinator, admin = set(), set(), set()
    for p in perms:
        key = (p.content_type.app_label, p.content_type.model)
        if key not in models:
            continue
        verb, _, model = p.codename.partition("_")
        if model != key[1] or verb not in ("view", "add", "change", "delete"):
            admin.add(p.pk)  # a custom permission: Admin has every permission of every SARA model
            continue
        if verb == "view":
            if model != AUDIT:
                if model not in NOT_FOR_VIEWER:
                    viewer.add(p.pk)
                coordinator.add(p.pk)
            admin.add(p.pk)
        else:
            if model not in ADMIN_ONLY and model not in READ_ONLY:
                coordinator.add(p.pk)
            if model not in READ_ONLY:
                admin.add(p.pk)
    for p in Permission.objects.filter(content_type__app_label="auth", codename__in=AUTH_PERMS):
        admin.add(p.pk)
    return {"Viewer": viewer, "Coordinator": coordinator, "Admin": admin}


def sync_roles(**kwargs):
    """Set each role group's permissions to exactly the wanted set. Idempotent; safe on every post_migrate."""
    # Core's receiver is connected before auth's, so on the last app's post_migrate the permissions of
    # that app would not exist yet: make sure every app's permissions exist before reading them.
    from django.contrib.auth.management import create_permissions

    for config in apps.get_app_configs():
        if config.models_module is not None:
            create_permissions(config, verbosity=0, apps=apps)
    wanted = wanted_permissions()
    for name in ROLE_GROUPS:
        group, _ = Group.objects.get_or_create(name=name)
        group.permissions.set(wanted[name])


def require_perm(perm):
    """Login required (redirect to the login page), then `perm` required (403)."""

    def decorator(view):
        @wraps(view)
        @login_required
        def inner(request, *args, **kwargs):
            if not request.user.has_perm(perm):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return inner

    return decorator
