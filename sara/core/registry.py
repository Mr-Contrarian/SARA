"""Module registry (spec 11a.7). Modules are discovered through the app registry, never imported."""
from django.apps import apps

DEFAULT = {"name": "", "menu": [], "help_pages": [], "report_providers": [], "exception_providers": []}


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
