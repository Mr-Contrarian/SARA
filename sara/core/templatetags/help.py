from django import template
from django.urls import reverse
from django.utils.html import format_html

from sara.core.guide import split_key

register = template.Library()


def help_mode_on(user):
    from sara.core.models import UserProfile

    if not getattr(user, "is_authenticated", False):
        return False
    return UserProfile.objects.filter(user=user, help_mode=True).exists()


@register.simple_tag(takes_context=True)
def help_icon(context, key):
    """A "?" link to the guide heading for `key` when the user's Help Mode is on, else nothing."""
    request = context.get("request")
    if request is None or not help_mode_on(request.user):
        return ""
    page, anchor = split_key(key)
    href = f"{reverse('help_page', args=[page])}#{anchor}"
    return format_html('<a class="help-icon" data-help-key="{}" href="{}">?</a>', key, href)
