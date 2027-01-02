"""Declared Contracts-section screens owned by core (stage 4b-2 section 1): clients, client class codes,
contracts, sites, locations and the asset register."""
from django.utils.html import format_html

from . import screens
from .screens import Column, ListScreen

HELP = "contracts-screens.using-the-contract-screens"
HELP_LOC = "locations-and-assets.using-the-locations-screen"
HELP_ASSETS = "locations-and-assets.using-the-assets-screen"

CLIENTS = ListScreen(
    key="core.clients", title="Clients", help_key=HELP,
    columns=[Column("code", "Code"), Column("name", "Name"), Column("notes", "Notes"), Column("active", "Active")],
    default_columns=["code", "name", "notes", "active"],
    model="core.Client", panel_form="sara.core.contract_forms.ClientForm", retire_field="active",
    can_delete=True,
)

def _target(o):
    """`Subsystem / Class` for a class code; the group's own name for a group code."""
    name = o.asset_class.name if o.asset_class_id else (o.class_group.name if o.class_group_id else "")
    sub = getattr(o, "subsystem_name", "")
    return f"{sub} / {name}" if sub and o.asset_class_id else (sub or name)


CLASS_CODES = ListScreen(
    key="core.class_codes", title="Client class codes", help_key=HELP,
    columns=[Column("client", "Client"), Column("target", "Subsystem / Class"), Column("code", "Code"),
             Column("barcode_required", "Barcode required"), Column("is_group", "Group"),
             Column("make_required", "Make required"), Column("model_required", "Model required"),
             Column("serial_required", "Serial required")],
    default_columns=["client", "target", "code", "barcode_required", "is_group", "make_required",
                     "model_required", "serial_required"],
    model="core.ClientClassCode",
    editable=("code", "barcode_required", "is_group", "make_required", "model_required", "serial_required"),
    can_add=True, add_fields=("client", "class_group", "asset_class", "code"), can_delete=True,
    display={"client": lambda o: o.client.code, "target": _target},
)

CONTRACTS = ListScreen(
    key="core.contracts", title="Contracts", help_key=HELP,
    columns=[Column("number", "Number"), Column("name", "Name"), Column("client", "Client"),
             Column("status", "Status"), Column("gst_setting", "GST mode"),
             Column("require_client_ref", "Client reference to issue"),
             Column("defect_category_list", "Defect categories"), Column("scale", "Severity scale")],
    default_columns=["number", "name", "client", "status", "gst_setting", "require_client_ref",
                     "defect_category_list", "scale"],
    model="core.Contract", panel_form="sara.core.contract_forms.ContractForm", can_delete=True,
    display={
        "client": lambda o: o.client.code,
        "defect_category_list": lambda o: o.defect_category_list.name if o.defect_category_list_id else "",
        "scale": lambda o: _scale_name(o),
    },
)


def _scale_name(contract):
    scale = getattr(contract, "severity_scale", None) if hasattr(contract, "severity_scale") else None
    return scale.name if scale else "None"


SITES = ListScreen(
    key="core.sites", title="Sites", help_key=HELP,
    columns=[Column("code", "Code"), Column("name", "Name"), Column("client", "Client"),
             Column("levels", "Location levels"), Column("ref_prefix", "Asset ref prefix"),
             Column("next_ref_number", "Next ref", numeric=True)],
    default_columns=["code", "name", "client", "levels", "ref_prefix", "next_ref_number"],
    model="core.Site", panel_form="sara.core.contract_forms.SiteForm", can_delete=True,
    display={"client": lambda o: o.client.code, "levels": lambda o: " / ".join(n for n in o.level_names() if n)},
)

LOCATIONS = ListScreen(
    key="core.locations", title="Locations", help_key=HELP_LOC,
    columns=[Column("level1", "Level 1"), Column("level2", "Level 2"), Column("level3", "Level 3"),
             Column("level4", "Level 4"), Column("assets", "Assets", numeric=True), Column("move", "Move")],
    default_columns=["level1", "level2", "level3", "level4", "assets", "move"],
    model="core.Location", editable=("level1", "level2", "level3", "level4"),
    can_add=True, add_fields=("level1", "level2", "level3", "level4"), can_delete=True,
    display={
        "assets": lambda o: o.assets.count(),
        "move": lambda o: format_html('<a href="{}">Move to...</a>', _move_url(o)),
    },
)


def _move_url(location):
    from django.urls import reverse

    return reverse("location_move", args=[location.pk])


ASSETS = ListScreen(
    key="core.assets", title="Assets", help_key=HELP_ASSETS,
    columns=[Column("asset_ref", "Asset ref"), Column("description", "Description"), Column("site", "Site"),
             Column("location", "Location"), Column("asset_class", "Class"), Column("make", "Make"),
             Column("model", "Model"), Column("barcode", "Barcode"), Column("status", "Status")],
    default_columns=["asset_ref", "description", "site", "location", "asset_class", "make", "model", "barcode",
                     "status"],
    model="core.Asset", panel_form="sara.core.contract_forms.AssetAddForm", page_size=100,
    display={
        "description": lambda o: o.value("description"),
        "site": lambda o: o.site.code,
        "location": lambda o: " / ".join(o.location.path()),
        "asset_class": lambda o: o.asset_class.name,
        "make": lambda o: o.value("manufacturer"),
        "model": lambda o: o.value("model"),
        "barcode": lambda o: o.value("barcode"),
    },
)


def register_all():
    for screen in (CLIENTS, CLASS_CODES, CONTRACTS, SITES, LOCATIONS, ASSETS):
        try:
            screens.get(screen.key)
        except KeyError:
            screens.register(screen)
