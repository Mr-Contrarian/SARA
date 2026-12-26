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


def clean_values(asset_class, values, *, client_id, asset_id=None, at=None):
    """Validate and normalise `values` (key -> raw value) for an asset of `asset_class`.

    Returns the cleaned dict with blank values dropped. Raises one ValidationError listing every problem.
    """
    by_key = {f.key: f for f in Field.objects.filter(active=True).select_related("value_list")}
    out, problems = {}, []
    for key, raw in (values or {}).items():
        field = by_key.get(key)
        if field is None:
            problems.append(f"unknown field {key}")
            continue
        if not field.applies_to(asset_class):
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
                    canonical = _manufacturer(value)
                    if canonical is None:
                        raise ValueError(f"{label}: '{value}' is not in list Manufacturers")
                    value = canonical
                else:
                    items = field.value_list.current_items(at)
                    if value not in items:
                        raise ValueError(f"{label}: '{value}' is not in list {field.value_list.name}")
        except ValueError as e:
            problems.append(str(e))
            continue
        if field.unique:
            clash = (
                Asset.objects.filter(
                    site__contract__client_id=client_id, status=Asset.Status.ACTIVE,
                    **{f"values__{key}__iexact": value},
                )
                .exclude(pk=asset_id)
                .order_by("asset_ref")
                .first()
            )
            if clash is not None:
                problems.append(f"{label} {value} is already used by {clash.asset_ref}")
                continue
        out[key] = value
    if problems:
        raise ValidationError(problems)
    return out
