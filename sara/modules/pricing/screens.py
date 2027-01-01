"""Declared Setup screens of Rate Card and Labour Card (stage 4b-1 section 2.7)."""
from sara.core import screens
from sara.core.screens import Column, ListScreen

LABOUR_CLASSES = ListScreen(
    key="pricing.labour_classes", title="Labour classes", help_key="labour-card.using-the-labour-setup-screens",
    columns=[Column("name", "Name")], default_columns=["name"],
    model="pricing.LabourClass", editable=("name",), can_add=True, can_delete=True,
)

LABOUR_ROLES = ListScreen(
    key="pricing.labour_roles", title="Labour roles", help_key="labour-card.using-the-labour-setup-screens",
    columns=[Column("name", "Role"), Column("labour_class", "Labour class"),
             Column("default_rate", "Default rate", numeric=True),
             Column("min_charge_hours", "Minimum charge (hours)", numeric=True),
             Column("cost_rate", "Cost rate", numeric=True)],
    default_columns=["name", "labour_class", "default_rate", "min_charge_hours", "cost_rate"],
    model="pricing.LabourRole", editable=("name", "labour_class", "default_rate", "min_charge_hours", "cost_rate"),
    can_add=True, add_fields=("labour_class", "name", "default_rate", "min_charge_hours", "cost_rate"),
    can_delete=True,
)

WORK_TYPES = ListScreen(
    key="pricing.work_types", title="Work types", help_key="labour-card.using-the-labour-setup-screens",
    columns=[Column("name", "Name"), Column("multiplier", "Rate multiplier", numeric=True)],
    default_columns=["name", "multiplier"],
    model="pricing.WorkType", editable=("name", "multiplier"), can_add=True, can_delete=True,
)


def register_all():
    for screen in (LABOUR_CLASSES, LABOUR_ROLES, WORK_TYPES):
        try:
            screens.get(screen.key)
        except KeyError:
            screens.register(screen)
