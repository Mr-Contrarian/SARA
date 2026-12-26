"""Core receivers: user profiles and role permissions."""
from django.contrib.auth import get_user_model
from django.db.models.signals import post_migrate, post_save

from . import roles


def _create_profile(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        from .models import UserProfile

        UserProfile.objects.get_or_create(user=instance)


def connect():
    post_save.connect(_create_profile, sender=get_user_model(), dispatch_uid="sara_create_profile")
    post_migrate.connect(roles.sync_roles, dispatch_uid="sara_role_permissions")
