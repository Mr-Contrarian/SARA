"""Natural keys for setup packages (stage 4d): how a record is named in a package file instead of by database id.

Class groups and classes go by path (`Group / Sub / Class`), frequencies by code, value lists by key, contracts by
number (name when the number is blank), sites by code, locations by their filled levels, roles by `Class / Role`.
Every lookup raises PackageError with a sentence the import screen can show.
"""
from decimal import Decimal

from .models import AssetClass, ClassGroup, Client, Contract, Frequency, Location, Site, ValueList
from .packages import PackageError

SEP = " / "


def check_name(name, what="name"):
    """A name that holds the path separator cannot be told apart from a path: refused at export."""
    if SEP in name:
        raise PackageError(f"The {what} '{name}' contains ' / ', which packages use to write paths. Rename it first.")
    return name


def dec(value, places=2):
    """A decimal as fixed-point text ('12.50'), None stays None."""
    if value is None:
        return None
    return f"{Decimal(value):.{places}f}"


def day(value):
    return value.isoformat() if value else None


# -- class tree --------------------------------------------------------------------------------------------------
def group_paths():
    """{group id: path} for every group."""
    rows = {g.pk: g for g in ClassGroup.objects.all()}
    out = {}

    def path(g):
        if g.pk not in out:
            name = check_name(g.name, "class group name")
            out[g.pk] = name if g.parent_id is None else path(rows[g.parent_id]) + SEP + name
        return out[g.pk]

    for g in rows.values():
        path(g)
    return out


def class_path(asset_class, paths=None):
    paths = paths if paths is not None else group_paths()
    return paths[asset_class.group_id] + SEP + check_name(asset_class.name, "asset class name")


def find_group(path):
    parent = None
    for name in path.split(SEP):
        parent = ClassGroup.objects.filter(parent=parent, name=name).first()
        if parent is None:
            raise PackageError(f"The class group '{path}' is not in this install.")
    return parent


def find_class(path):
    group_path, _, name = path.rpartition(SEP)
    if not group_path:
        raise PackageError(f"'{path}' is not a class path (Group / Class).")
    group = find_group(group_path)
    obj = AssetClass.objects.filter(group=group, name=name).first()
    if obj is None:
        raise PackageError(f"The asset class '{path}' is not in this install.")
    return obj


# -- other natural keys ------------------------------------------------------------------------------------------
def find_frequency(code):
    obj = Frequency.objects.filter(code=code).first()
    if obj is None:
        raise PackageError(f"The frequency '{code}' is not in this install.")
    return obj


def find_value_list(key):
    obj = ValueList.objects.filter(key=key).first()
    if obj is None:
        raise PackageError(f"The value list '{key}' is not in this install.")
    return obj


def find_client(code):
    obj = Client.objects.filter(code=code).first()
    if obj is None:
        raise PackageError(f"The client '{code}' is not in this install.")
    return obj


def contract_key(contract):
    return contract.number or contract.name


def find_contract(client, key):
    matches = [c for c in Contract.objects.filter(client=client) if contract_key(c) == key]
    if not matches:
        raise PackageError(f"The contract '{key}' is not in this install.")
    return matches[0]


def find_site(client, code):
    obj = Site.objects.filter(client=client, code=code).first()
    if obj is None:
        raise PackageError(f"The site '{code}' is not in this install.")
    return obj


def location_path(location):
    return SEP.join(location.path())


def find_location(site, path):
    for loc in Location.objects.filter(site=site):
        if location_path(loc) == path:
            return loc
    raise PackageError(f"The location '{path}' is not on site {site.code} in this install.")


def client_of(install):
    """The client a client-layer package is about: the install's scope names it by code."""
    scope = (install or {}).get("scope") or {}
    return scope.get("client")


# -- client layer helpers (stage 4d brief 3) -------------------------------------------------------------------------
def plain(obj, names):
    """{name: JSON value} of the plain fields: decimals as text, dates as ISO text, everything else as stored."""
    out = {}
    for name in names:
        value = getattr(obj, name)
        if isinstance(value, Decimal):
            value = f"{value:f}"
        elif hasattr(value, "isoformat"):
            value = value.isoformat()
        out[name] = value
    return out


def assign(obj, row, names):
    """Set the plain fields from a row (text back to the field's own type)."""
    for name in names:
        if name not in row:  # a package made before the field existed keeps the model's default
            continue
        field = obj._meta.get_field(name)
        value = row[name]
        setattr(obj, name, None if value is None and field.null else field.to_python(value))


def scope_client(scope):
    """The client a client layer export is about, or None when the install does not have it (then nothing exports)."""
    code = (scope or {}).get("client")
    return Client.objects.filter(code=code).first() if code else None


def scope_code(install):
    code = client_of(install)
    if not code:
        raise PackageError("This package section needs a client; the file names none.")
    return code


def install_client(install):
    """The client a row is written under (the clients section has made it by then)."""
    return find_client(scope_code(install))


def contract_of(install, key):
    return find_contract(install_client(install), key)


def upsert(model, lookup, values):
    """The row found by `lookup` (or a new one) brought to `values`, validated and saved."""
    from .packages import save_model

    obj = model.objects.filter(**lookup).first() or model(**lookup)
    for name, value in values.items():
        setattr(obj, name, value)
    return save_model(obj)


def decimal_or_none(value):
    return None if value is None else Decimal(value)
