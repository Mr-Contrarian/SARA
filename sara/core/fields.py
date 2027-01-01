"""Field library helpers (spec 5a.3): which fields apply, and validation of stored asset values."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError

from .models import Asset, Field, Manufacturer, ManufacturerAlias

YES = {"yes", "y", "true"}
NO = {"no", "n", "false"}


def active_field_keys():
    return set(Field.objects.filter(active=True).values_list("key", flat=True))


def fields_for_class(asset_class):
    """Active fields that apply to the class, ordered by (order, key)."""
    return [f for f in Field.objects.filter(active=True).order_by("order", "key") if f.applies_to(asset_class)]


def customer_field_keys() -> list[str]:
    """Keys of the active fields whose audience is customer, in field order (spec 5a.3)."""
    return list(
        Field.objects.filter(active=True, audience=Field.Audience.CUSTOMER).order_by("order", "key")
        .values_list("key", flat=True)
    )


def field_for_role(role):
    """The active field with this role, or None."""
    if not role:
        return None
    return Field.objects.filter(active=True, role=role).first()


def role_keys():
    """{role: field key} of every active field that has a role, in one query (a list resolves its roles once)."""
    return dict(Field.objects.filter(active=True).exclude(role="").values_list("role", "key"))


def _is_blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def _number(value):
    if isinstance(value, bool):
        raise ValueError
    d = Decimal(str(value).strip()) if not isinstance(value, Decimal) else value
    if not d.is_finite():
        raise ValueError
    text = format(d.normalize(), "f")
    return "0" if text in ("-0", "") else text


def _date(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        return date.fromisoformat(value.strip()).isoformat()
    raise ValueError


def _yesno(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        v = value.strip().lower()
        if v in YES:
            return True
        if v in NO:
            return False
    raise ValueError


def _manufacturer(value):
    wanted = str(value).strip().lower()
    m = Manufacturer.objects.filter(name__iexact=wanted).first()
    if m is None:
        alias = ManufacturerAlias.objects.filter(alias__iexact=wanted).select_related("manufacturer").first()
        m = alias.manufacturer if alias else None
    return m.name if m else None


def _hold(taken, text, pk, ref):
    """Remember the first two holders of a value (the second answers for the first one's own asset)."""
    held = taken.setdefault(text, [])
    if len(held) < 2:
        held.append((pk, ref))


def _first_other(held, asset_id):
    """The asset ref of the first holder that is not the asset itself, or None."""
    for pk, ref in held or ():
        if pk != asset_id:
            return ref
    return None


def is_unique(field) -> bool:
    """A field whose value no two active assets of one client may share: the flag, and always the client asset ID
    (stage 4c-2 brief 2.5; a refused duplicate names the other asset)."""
    return bool(field.unique) or field.role == Field.Role.CLIENT_ASSET_ID


class ValueCleaner:
    """`clean_values` with its lookups held for many assets (the register import cleans thousands of rows).

    Same rules and messages as `clean_values`; fields, field applicability, list items and manufacturers are
    read once instead of once per value."""

    def __init__(self, *, client_id, at=None, bulk=False, site_id=None):
        """`bulk=True` (the register import): the client's existing values of unique fields and the manufacturers
        and their aliases are each read once, in one query, instead of one query per value. Same results."""
        self.client_id, self.at, self.bulk, self.site_id = client_id, at, bulk, site_id
        self._site_taken = None  # bulk: {lower site ref: [(asset pk, asset ref)]} of the site's active assets
        self._taken = None  # bulk: {field key: {lower value: [(asset pk, asset ref)]}}, the first two holders
        self._make_names = None  # bulk: (names, aliases), each lower text -> manufacturer name
        self.by_key = {
            f.key: f
            for f in Field.objects.filter(active=True).select_related("value_list").prefetch_related(
                "applies_to_groups", "applies_to_classes")
        }
        self._applies = {}
        self._chains = {}
        self._items = {}
        self._makes = {}

    def applies(self, field, asset_class):
        key = (field.pk, asset_class.pk)
        if key not in self._applies:
            groups = {g.pk for g in field.applies_to_groups.all()}
            classes = {c.pk for c in field.applies_to_classes.all()}
            if not groups and not classes:
                result = True
            elif asset_class.pk in classes:
                result = True
            else:
                if asset_class.group_id not in self._chains:
                    self._chains[asset_class.group_id] = (
                        {g.pk for g in asset_class.group.ancestors()} | {asset_class.group_id})
                result = bool(self._chains[asset_class.group_id] & groups)
            self._applies[key] = result
        return self._applies[key]

    def items(self, field):
        if field.pk not in self._items:
            self._items[field.pk] = field.value_list.current_items(self.at)
        return self._items[field.pk]

    def manufacturer(self, value):
        wanted = str(value).strip().lower()
        if wanted not in self._makes:
            if self.bulk:
                if self._make_names is None:
                    self._make_names = (
                        {m.name.strip().lower(): m.name for m in Manufacturer.objects.order_by("-pk")},
                        {a.alias.strip().lower(): a.manufacturer.name
                         for a in ManufacturerAlias.objects.select_related("manufacturer").order_by("-pk")},
                    )
                names, aliases = self._make_names
                self._makes[wanted] = names.get(wanted) or aliases.get(wanted)
            else:
                self._makes[wanted] = _manufacturer(value)
        return self._makes[wanted]

    def _clash(self, field, value, asset_id):
        """The asset ref of the first active asset of the client holding `value` in this unique field (case
        ignored), or None."""
        if not self.bulk:
            clash = (
                Asset.objects.filter(
                    site__client_id=self.client_id, status=Asset.Status.ACTIVE,
                    **{f"values__{field.key}__iexact": value},
                )
                .exclude(pk=asset_id)
                .order_by("asset_ref")
                .first()
            )
            return clash.asset_ref if clash is not None else None
        if self._taken is None:
            keys = [k for k, f in self.by_key.items() if is_unique(f)]
            self._taken = {k: {} for k in keys}
            if keys:
                rows = Asset.objects.filter(site__client_id=self.client_id, status=Asset.Status.ACTIVE).order_by(
                    "asset_ref").values_list("pk", "asset_ref", *[f"values__{k}" for k in keys])
                for pk, ref, *held in rows.iterator():
                    for key, text in zip(keys, held):
                        if text is not None:
                            _hold(self._taken[key], str(text).lower(), pk, ref)
        return _first_other(self._taken.get(field.key, {}).get(str(value).lower()), asset_id)

    def _site_clash(self, field, value, asset_id):
        """The asset ref of the site's active asset holding this site asset ref (case ignored), or None."""
        if self.site_id is None:
            return None
        if not self.bulk:
            clash = (
                Asset.objects.filter(site_id=self.site_id, status=Asset.Status.ACTIVE,
                                     **{f"values__{field.key}__iexact": value})
                .exclude(pk=asset_id).order_by("asset_ref").first())
            return clash.asset_ref if clash is not None else None
        if self._site_taken is None:
            self._site_taken = {}
            rows = Asset.objects.filter(site_id=self.site_id, status=Asset.Status.ACTIVE).order_by(
                "asset_ref").values_list("pk", "asset_ref", f"values__{field.key}")
            for pk, ref, text in rows.iterator():
                if text is not None:
                    _hold(self._site_taken, str(text).lower(), pk, ref)
        return _first_other(self._site_taken.get(str(value).lower()), asset_id)

    def clean(self, asset_class, values, asset_id=None):
        out, problems = {}, []
        for key, raw in (values or {}).items():
            field = self.by_key.get(key)
            if field is None:
                problems.append(f"unknown field {key}")
                continue
            if not self.applies(field, asset_class):
                problems.append(f"{key} does not apply to {asset_class.name}")
                continue
            if _is_blank(raw):
                continue
            label = field.label
            try:
                if field.type == Field.Type.TEXT:
                    value = str(raw).strip()
                elif field.type == Field.Type.NUMBER:
                    try:
                        value = _number(raw)
                    except (ValueError, InvalidOperation, TypeError):
                        raise ValueError(f"{label}: not a number") from None
                elif field.type == Field.Type.DATE:
                    try:
                        value = _date(raw)
                    except (ValueError, TypeError):
                        raise ValueError(f"{label}: not a date (YYYY-MM-DD)") from None
                elif field.type == Field.Type.YESNO:
                    try:
                        value = _yesno(raw)
                    except ValueError:
                        raise ValueError(f"{label}: not yes or no") from None
                else:  # list
                    value = str(raw).strip()
                    if field.role == Field.Role.MANUFACTURER:
                        canonical = self.manufacturer(value)
                        if canonical is None:
                            raise ValueError(f"{label}: '{value}' is not in list Manufacturers")
                        value = canonical
                    elif value not in self.items(field):
                        raise ValueError(f"{label}: '{value}' is not in list {field.value_list.name}")
            except ValueError as e:
                problems.append(str(e))
                continue
            if field.role == Field.Role.SITE_REF:
                clash = self._site_clash(field, value, asset_id)
                if clash is not None:
                    problems.append(f"Site asset ref {value} is already on {clash}.")
                    continue
            elif is_unique(field):
                clash = self._clash(field, value, asset_id)
                if clash is not None:
                    problems.append(f"{label} {value} is already used by {clash}")
                    continue
            out[key] = value
        if problems:
            raise ValidationError(problems)
        return out


def clean_values(asset_class, values, *, client_id, asset_id=None, at=None, site_id=None):
    """Validate and normalise `values` (key -> raw value) for an asset of `asset_class`.

    Returns the cleaned dict with blank values dropped. Raises one ValidationError listing every problem.
    """
    return ValueCleaner(client_id=client_id, at=at, site_id=site_id).clean(asset_class, values, asset_id)
