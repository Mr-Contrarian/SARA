"""Template context of the app shell (stage 3a brief section 4): menu, active section, preferences."""
import sara

from django.conf import settings

from . import registry
from .models import CompanyDetails, UserProfile


def _company_name(request):
    """The company name from the Company details screen; the SARA_COMPANY_NAME setting when that is blank.

    Read once per request: the help tags re-run this context processor for every icon."""
    if not hasattr(request, "_shell_company"):
        name = CompanyDetails.objects.filter(pk=1).values_list("name", flat=True).first()
        request._shell_company = name or settings.SARA_COMPANY_NAME
    return request._shell_company


def menu_for(request):
    """The user's visible menu, built once per request."""
    if not hasattr(request, "_shell_menu"):
        request._shell_menu = registry.menu(request.user) if request.user.is_authenticated else []
    return request._shell_menu


def active_section(request, menu):
    """'home', or the key of the section of the first menu entry whose path prefixes the request path.

    A section page (/s/<key>/) belongs to its own section."""
    path = request.path
    parts = path.strip("/").split("/")
    if len(parts) == 2 and parts[0] == "s" and any(s["key"] == parts[1] for s in menu):
        return parts[1]
    for section in menu:
        for entry in section["entries"]:
            if path.startswith(entry["url"]):
                return section["key"]
    return "home"


def shell(request):
    user = request.user
    menu = menu_for(request)
    text_size, density = "m", "comfortable"
    if user.is_authenticated:
        profile = UserProfile.objects.filter(user=user).first()
        if profile:
            text_size, density = profile.text_size, profile.density
    classes = [f"ts-{text_size}"]
    if density == "compact":
        classes.append("density-compact")
    return {
        "shell_menu": menu,
        "shell_active": active_section(request, menu) if user.is_authenticated else "",
        "shell_body_class": " ".join(classes),
        "shell_company": _company_name(request),
        "shell_version": sara.__version__,
        "shell_text_size": text_size,
        "shell_density": density,
        "shell_text_sizes": UserProfile.TEXT_SIZES,
        "shell_densities": UserProfile.DENSITIES,
    }
