"""Module registry (spec 11a.7). Modules are discovered through the app registry, never imported.

Also builds the shell menu and the "Needs you" list (spec 11c rules 2 and 5)."""
import logging

from django.apps import apps
from django.urls import NoReverseMatch, reverse
from django.utils.module_loading import import_string

logger = logging.getLogger("sara.shell")

# Exception providers (stage 4 brief 3.1). A module lists entries in sara_module["exception_providers"]:
#     {"kind": "unpriced", "actions": ["accept", "skip_row"], "check": "sara.modules.pricing.exceptions.unpriced"}
# `check` is a dotted path, resolved with import_string at first use. Return Review calls it for each evaluated
# Pass or Fail row that has work orders:
#     check(row) -> [{"kind", "message", "column"}]   message without the "{sheet} row {n}: " prefix
#     row = {"contract_id", "class_id", "rate_variant",
#            "work_orders": [{"frequency_id", "frequency_code", "rule_id", "billable", "billing_mode"}]}
# Return Review merges each provider kind into its KINDS and RANK (after the built-in kinds, in registry order).
DEFAULT = {
    "name": "", "menu": [], "needs_you": [], "help_pages": [], "report_providers": [], "exception_providers": [],
}

# The fixed section order and names of spec 11c rule 2.
SECTIONS = [
    ("setup", "Setup"),
    ("contracts", "Contracts"),
    ("rounds", "Rounds"),
    ("returns", "Returns"),
    ("quotes", "Quotes"),
    ("reports", "Reports"),
    ("admin", "Admin"),
]
SECTION_KEYS = [k for k, _ in SECTIONS]
MENU_KEYS = ("section", "label", "url", "perm")


def modules():
    """Declared `sara_module` dicts of every installed app that has one, in INSTALLED_APPS order."""
    out = []
    for config in apps.get_app_configs():
        declared = getattr(config, "sara_module", None)
        if declared is None:
            continue
        entry = {**DEFAULT, **declared, "label": config.label}
        entry["help_key"] = help_key_for(entry)
        out.append(entry)
    return out


def help_key_for(entry):
    """The help key of a module's setup section: first guide page, its Overview heading."""
    pages = entry["help_pages"]
    return f"{pages[0]}.overview" if pages else ""


def exception_providers():
    return [p for m in modules() for p in m["exception_providers"]]


def report_providers():
    return [p for m in modules() for p in m["report_providers"]]


def report_menu(user):
    """Reports the user may open: [{"key", "label", "url"}] from the report providers (stage 4 brief 8.1, 13.11).

    A provider may carry `"available": "dotted.path"`, resolved at call time with import_string and called with the
    provider; a falsy answer hides it (its needs are not met). A failing check hides the report too."""
    out = []
    for provider in report_providers():
        if not visible(user, provider["perm"]):
            continue
        check = provider.get("available")
        try:
            if check and not import_string(check)(provider):
                continue
            url = resolve_url(provider["url"])
        except Exception:
            logger.exception("Report provider %s is unavailable", provider.get("key"))
            continue
        out.append({"key": provider["key"], "label": provider["title"], "url": url})
    return out


def declared_menus():
    """[(owner name, entry)] for core first, then each module in INSTALLED_APPS order."""
    from . import shell

    out = [("core", e) for e in shell.CORE_MENU]
    for m in modules():
        out.extend((m["name"] or m["label"], e) for e in m["menu"])
    return out


def resolve_url(target):
    """A path starting with / is used as is; anything else is a URL name. Raises NoReverseMatch."""
    if target.startswith("/"):
        return target
    return reverse(target)


def entry_problems(entry):
    """The problems of one menu entry, each as the text that follows 'Menu entry ...: ' in sara.E001."""
    if not isinstance(entry, dict):
        return ["missing 'section'"]
    problems = [f"missing '{k}'" for k in MENU_KEYS if k not in entry]
    if "section" in entry and entry["section"] not in SECTION_KEYS:
        problems.append(f"unknown section '{entry['section']}'")
    if "url" in entry:
        try:
            resolve_url(entry["url"])
        except NoReverseMatch:
            problems.append(f"URL '{entry['url']}' does not resolve")
    return problems


def visible(user, perm):
    if perm == "superuser":
        return bool(user.is_superuser)
    return user.has_perm(perm)


def menu(user):
    """Visible entries grouped by section: [{"key", "name", "entries": [{"label", "url", "admin"}]}]."""
    by_section = {k: [] for k in SECTION_KEYS}
    for _owner, entry in declared_menus():
        if entry_problems(entry):
            continue
        if not visible(user, entry["perm"]):
            continue
        url = resolve_url(entry["url"])
        by_section[entry["section"]].append(
            {"label": entry["label"], "url": url, "admin": url.startswith("/admin/")}
        )
    by_section["reports"].extend({"label": r["label"], "url": r["url"], "admin": False} for r in report_menu(user))
    return [
        {"key": key, "name": name, "entries": by_section[key]} for key, name in SECTIONS if by_section[key]
    ]


def needs_you(user):
    """Items of core's providers, then each module's in INSTALLED_APPS order. A failing provider is skipped."""
    from . import shell

    paths = list(shell.CORE_NEEDS_YOU)
    for m in modules():
        paths.extend(m["needs_you"])
    items = []
    for path in paths:
        try:
            items.extend(import_string(path)(user))
        except Exception:
            logger.exception("Needs-you provider %s failed", path)
    return items
