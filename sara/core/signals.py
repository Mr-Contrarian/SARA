"""Core receivers: user profiles and role permissions."""
from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db.models.signals import post_migrate, post_save

ROLE_GROUPS = ("Admin", "Coordinator", "Viewer")
READ_ONLY_MODELS = {"auditentry", "helptopic"}


def _create_profile(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        from .models import UserProfile

        UserProfile.objects.get_or_create(user=instance)


def sara_permissions():
    """Permissions on every core and module model, plus users and groups for Admin."""
    perms = Permission.objects.filter(content_type__app_label="core") | Permission.objects.filter(
        content_type__app_label__in=[
            c.label for c in apps.get_app_configs() if c.name.startswith("sara.modules.")
        ]
    )
    return perms.select_related("content_type")


def assign_role_permissions(sender, **kwargs):
    """Admin: everything incl. users. Coordinator: add/change/delete/view the setup models
    (audit and help topics are view-only). Viewer: view only."""
    last = [c for c in apps.get_app_configs() if c.models_module is not None][-1]
    if sender.label != last.label:
        return
    groups = {g.name: g for g in Group.objects.filter(name__in=ROLE_GROUPS)}
    if len(groups) != len(ROLE_GROUPS):
        return
    domain = list(sara_permissions())
    user_perms = list(
        Permission.objects.filter(content_type__app_label="auth", content_type__model__in=["user", "group"])
    )
    groups["Admin"].permissions.set(domain + user_perms)
    coordinator, viewer = [], []
    for p in domain:
        verb = p.codename.split("_", 1)[0]
        model = p.content_type.model
        if verb == "view":
            coordinator.append(p)
            viewer.append(p)
        elif model not in READ_ONLY_MODELS and model != "userprofile":
            coordinator.append(p)
    groups["Coordinator"].permissions.set(coordinator)
    groups["Viewer"].permissions.set(viewer)


def connect():
    post_save.connect(_create_profile, sender=get_user_model(), dispatch_uid="sara_create_profile")
    post_migrate.connect(assign_role_permissions, dispatch_uid="sara_role_permissions")
