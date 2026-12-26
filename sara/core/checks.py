"""System checks for the module registry (stage 3a brief 3.1)."""
from django.core import checks

from . import registry


@checks.register()
def menu_entries(app_configs=None, **kwargs):
    errors = []
    for owner, entry in registry.declared_menus():
        label = entry.get("label", "?") if isinstance(entry, dict) else "?"
        for problem in registry.entry_problems(entry):
            errors.append(checks.Error(f"Menu entry '{label}' of {owner}: {problem}.", id="sara.E001"))
    return errors
