from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import guide, registry, screens, shell
from .context import menu_for
from .models import UserProfile


def _safe_next(request):
    """The `next` field (or the referer) when it stays on this host, else Home."""
    target = request.POST.get("next") or request.headers.get("referer") or ""
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        target = "/"
    return target


@login_required
def home(request):
    sections = [{**s, "purpose": shell.PURPOSE.get(s["key"], "")} for s in menu_for(request)]
    needs = [
        {**item, "tone": shell.KIND_TONE.get(item["kind"], "neutral"), "kind_label": item["kind"].capitalize()}
        for item in registry.needs_you(request.user)
    ]
    return render(request, "sara/home.html", {"sections": sections, "needs": needs})


@login_required
def section_page(request, key):
    section = next((s for s in menu_for(request) if s["key"] == key), None)
    if section is None:
        raise Http404("No such section")
    return render(request, "sara/section.html", {
        "section": section, "purpose": shell.PURPOSE.get(key, ""), "crumbs": [("Home", "/")],
    })


@login_required
@require_POST
def prefs(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    if request.POST.get("text_size") in dict(UserProfile.TEXT_SIZES):
        profile.text_size = request.POST["text_size"]
    if request.POST.get("density") in dict(UserProfile.DENSITIES):
        profile.density = request.POST["density"]
    profile.save()
    return redirect(_safe_next(request))


@login_required
@require_POST
def grid_columns(request, screen_key):
    try:
        screen = screens.get(screen_key)
    except KeyError:
        raise Http404("No such screen") from None
    if not isinstance(screen, screens.ListScreen):
        raise Http404("No such screen")
    raw = request.POST.get("columns")
    if raw is None:
        # Without the script the form posts a checkbox and a position per column.
        shown = request.POST.getlist("show")
        keyed = []
        for i, c in enumerate(screen.columns):
            if c.key in shown:
                try:
                    pos = int(request.POST.get(f"pos-{c.key}", ""))
                except ValueError:
                    pos = len(screen.columns) + i
                keyed.append((pos, i, c.key))
        raw = ",".join(k for _, _, k in sorted(keyed))
    screens.save_columns(request.user, screen, raw)
    return redirect(_safe_next(request))


@login_required
def help_index(request):
    pages = []
    for page in guide.GUIDE_PAGES:
        text = guide.read_page(page)
        if text is not None:
            pages.append({"page": page, "title": guide.page_title(text)})
    return render(request, "sara/help_index.html", {"pages": pages})


@login_required
def help_page(request, page):
    text = guide.read_page(page)
    if text is None:
        raise Http404("No such guide page")
    return render(
        request,
        "sara/help_page.html",
        {"page": page, "title": guide.page_title(text), "body": guide.render(text)},
    )


@login_required
@require_POST
def help_mode_toggle(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    profile.help_mode = not profile.help_mode
    profile.save()
    return redirect(_safe_next(request))


@login_required
def local_media(request, path):
    """Stored files for the local single-user install (stage 4a6 1.3): only when SARA_LOCAL=1, login required."""
    from django.conf import settings
    from django.views.static import serve

    if not settings.SARA_LOCAL:
        raise Http404("Media files are not served by this install.")
    return serve(request, path, document_root=settings.MEDIA_ROOT)


def permission_denied(request, exception=None):
    return render(request, "sara/403.html", status=403)


def not_found(request, exception=None):
    return render(request, "sara/404.html", status=404)
