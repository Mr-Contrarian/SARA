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


RATE_LINES = ListScreen(
    key="pricing.rate_lines", title="Rate lines", help_key="rate-card.using-the-rate-lines-screen",
    columns=[Column("contract", "Contract"), Column("kind", "Kind"), Column("asset_class", "Class"),
             Column("frequency", "Frequency"), Column("variant", "Variant"),
             Column("unit_price", "Unit price", numeric=True), Column("sor_code", "SOR code"),
             Column("description", "Description")],
    default_columns=["contract", "kind", "asset_class", "frequency", "variant", "unit_price", "sor_code",
                     "description"],
    model="pricing.RateLine",
    editable=("asset_class", "frequency", "variant", "unit_price", "sor_code", "description"),
    can_add=True,
    add_fields=("contract", "kind", "asset_class", "frequency", "variant", "unit_price", "sor_code", "description"),
    can_delete=True,
    display={"contract": lambda o: o.contract.number,
             "frequency": lambda o: o.frequency.code if o.frequency_id else ""},
)

LABOUR_RATES = ListScreen(
    key="pricing.contract_labour_rates", title="Contract labour rates",
    help_key="labour-card.using-the-contract-labour-rates-screen",
    columns=[Column("contract", "Contract"), Column("role", "Role"), Column("work_type", "Work type"),
             Column("explicit_rate", "Explicit rate", numeric=True),
             Column("rate_override", "Rate override", numeric=True)],
    default_columns=["contract", "role", "work_type", "explicit_rate", "rate_override"],
    model="pricing.ContractLabourRate", editable=("role", "work_type", "explicit_rate", "rate_override"),
    can_add=True, add_fields=("contract", "role", "work_type", "explicit_rate", "rate_override"), can_delete=True,
    display={"contract": lambda o: o.contract.number,
             "work_type": lambda o: o.work_type.name if o.work_type_id else "All time bands"},
)


def register_all():
    for screen in (LABOUR_CLASSES, LABOUR_ROLES, WORK_TYPES, RATE_LINES, LABOUR_RATES):
        try:
            screens.get(screen.key)
        except KeyError:
            screens.register(screen)
