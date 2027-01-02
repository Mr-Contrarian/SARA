"""Module registry (spec 11a.7). Modules are discovered through the app registry, never imported.

Also builds the shell menu and the "Needs you" list (spec 11c rules 2 and 5).

Exception provider interface (stage 4 brief 3.1)
------------------------------------------------
A module adds checks to Return Review without Returns importing it. It lists entries in
`sara_module["exception_providers"]`:

    {"kind": "example_kind", "actions": ["accept", "skip_row"], "check": "sara.modules.example.exceptions.example_check"}

- `kind`: the exception kind name. Return Review merges it into its KINDS (kind -> allowed actions) and RANK
  (display order) at first use, never at import: after the built-in kinds, in registry order. A kind a provider
  adds is not routine (it never joins ROUTINE_KINDS), so approval shows it until the coordinator resolves it.
- `actions`: the resolutions the coordinator may choose for that kind (for example "accept", "skip_row").
- `check`: a dotted path, resolved with `import_string` at first use. Return Review calls it once for each
  evaluated Pass or Fail row that has work orders:

      check(row) -> [{"kind": str, "message": str, "column": str}]

  `row` is a dict:

      {"contract_id": int, "class_id": int, "rate_variant": str,
       "work_orders": [{"frequency_id": int, "frequency_code": str, "rule_id": int,
                        "billable": bool, "billing_mode": "per_asset" | "fixed_per_round"}]}

  `rate_variant` is the variant that will apply: the row's variant when it gives one, else the asset's.
  Each returned dict is one finding. `message` has no "{sheet} row {n}: " prefix (Return Review adds it);
  `column` is the row-1 key of the cell the finding is about, or "" for the whole row; `kind` is normally the
  provider's own kind. Return an empty list when the row is fine. A check reads only; it writes nothing."""
import logging

from django.apps import apps
from django.urls import NoReverseMatch, reverse
from django.utils.module_loading import import_string

logger = logging.getLogger("sara.shell")

# Exception provider interface: see the module docstring.
DEFAULT = {
    "name": "", "menu": [], "needs_you": [], "help_pages": [], "report_providers": [], "data_sources": [], "exception_providers": [],
    "asset_history": [], "move_impact": [], "package_providers": [], "apis": {},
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


def asset_history(asset_id):
    """The asset's history for its record, newest first: each `sara_module["asset_history"]` provider (a dotted path,
    called `provider(asset_id)`) returns dicts {"round", "date", "result", "technician", "notes"}. A failing one is skipped."""
    rows = []
    for m in modules():
        for path in m["asset_history"]:
            try:
                rows.extend(import_string(path)(asset_id))
            except Exception:
                logger.exception("Asset history provider %s failed", path)
    return sorted(rows, key=lambda r: (r.get("date") is not None, r.get("date"), r.get("order", 0)), reverse=True)


def move_impact(asset_ids, location_id):
    """What moving these assets to the location changes outside core: each `sara_module["move_impact"]` provider
    (`provider(asset_ids, location_id)`) returns [{"label", "count", "details": [text]}]. A failing one is skipped."""
    items = []
    for m in modules():
        for path in m["move_impact"]:
            try:
                items.extend(import_string(path)(list(asset_ids), location_id))
            except Exception:
                logger.exception("Move impact provider %s failed", path)
    return items


def module_api(key):
    """A module's public api registered in `sara_module["apis"][key]` (a dotted module path), imported here so the
    consumer never imports the providing module (4a8: reports reach the layouts of customer_reports this way).
    None when no installed module registered it."""
    from importlib import import_module

    for m in modules():
        path = m["apis"].get(key)
        if path:
            return import_module(path)
    return None


def data_source(kind):
    """The report data source a module registered for a template kind (spec 10, 11a rule 7), or None.

    `sara_module["data_sources"]` entries: {"kind": "quote", "build": "dotted.path", "list": "dotted.path"}; the
    dotted paths are resolved here with import_string, so the consumer never imports the providing module. Returns
    {"build": callable, "list": callable or None}."""
    for m in modules():
        for entry in m["data_sources"]:
            if entry["kind"] == kind:
                lister = entry.get("list")
                return {"build": import_string(entry["build"]), "list": import_string(lister) if lister else None,
                        "client": import_string(entry["client"]) if entry.get("client") else None,
                        "defect_quotes": import_string(entry["defect_quotes"]) if entry.get("defect_quotes") else None}
    return None


def package_providers():
    """Setup package providers (see sara.core.packages): core's sections, then each module's in INSTALLED_APPS order.
    A provider is a dotted path to a Provider subclass or instance; a section key is unique."""
    from . import packages

    paths = list(packages.CORE_PROVIDERS)
    for m in modules():
        paths.extend(m["package_providers"])
    out, seen = [], set()
    for path in paths:
        obj = import_string(path) if isinstance(path, str) else path
        provider = obj() if isinstance(obj, type) else obj
        if provider.key in seen:
            raise ValueError(f"Two package providers share the section key '{provider.key}'.")
        seen.add(provider.key)
        out.append(provider)
    return out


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
