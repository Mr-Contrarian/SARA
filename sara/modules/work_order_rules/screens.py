"""Declared screen of the work order rules (stage 4b-2 section 1.7)."""
from sara.core import screens
from sara.core.screens import Column, ListScreen

RULES = ListScreen(
    key="work_order_rules.rules", title="Work order rules", help_key="work-order-rules.using-the-rules-screen",
    columns=[Column("contract", "Contract"), Column("site", "Site"), Column("class_group", "Class group"),
             Column("frequency", "Frequency"), Column("scope_locations", "Scope"),
             Column("client_wo", "Client work order"), Column("contractor_wo", "Contractor work order"),
             Column("valid_from", "Valid from"), Column("valid_to", "Valid to"), Column("billable", "Billable"),
             Column("billing_mode", "Billing"), Column("fixed_amount", "Fixed amount", numeric=True)],
    default_columns=["contract", "site", "class_group", "frequency", "scope_locations", "client_wo",
                     "contractor_wo", "valid_from", "valid_to", "billable", "billing_mode", "fixed_amount"],
    model="work_order_rules.WorkOrderRule",
    editable=("contract", "site", "class_group", "frequency", "scope_locations", "client_wo", "contractor_wo",
              "valid_from", "valid_to", "billable", "billing_mode", "fixed_amount"),
    can_add=True,
    add_fields=("contract", "site", "class_group", "frequency", "scope_locations", "client_wo", "contractor_wo",
                "valid_from", "valid_to", "billable", "billing_mode", "fixed_amount"),
    can_delete=True,
    display={"scope_locations": lambda o: ", ".join(" / ".join(n.path()) for n in o.scope_locations.all())
             or "Whole site",
             "valid_to": lambda o: o.valid_to or "Open"},
)


def register_all():
    try:
        screens.get(RULES.key)
    except KeyError:
        screens.register(RULES)
