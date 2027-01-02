"""Shared records every module needs (spec 11a.2). Core imports no module."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MinValueValidator, RegexValidator
from django.db import connection, models
from django.db.models.functions import Lower, Trim
from django.utils import timezone


class Timestamped(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Client(Timestamped):
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=40, unique=True)
    notes = models.TextField(blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} {self.name}"


class Contract(Timestamped):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        CLOSED = "closed", "Closed"

    class Gst(models.TextChoices):
        EXCLUSIVE = "exclusive", "Prices exclude GST (GST added)"
        INCLUSIVE = "inclusive", "Prices include GST"
        NONE = "none", "No GST"

    class MultiFrequencyRule(models.TextChoices):
        SUPERSEDE = "supersede", "Higher frequency supersedes"
        EACH = "each", "Bill each frequency"

    client = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="contracts")
    name = models.CharField(max_length=200)
    number = models.CharField(max_length=60, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    parts_markup_pct = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    markup_on_hire = models.BooleanField(default=False, db_default=False, help_text="Apply the parts markup to equipment hire lines of a quote.")
    gst_setting = models.CharField(max_length=20, choices=Gst.choices, default=Gst.EXCLUSIVE)
    multi_frequency_rule = models.CharField(
        max_length=20, choices=MultiFrequencyRule.choices, default=MultiFrequencyRule.EACH
    )
    require_client_ref = models.BooleanField(default=True)
    defect_category_list = models.ForeignKey(
        "ValueList", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        help_text="The value list this contract's defects pick a category from. Blank: no defect category.")

    class Meta:
        ordering = ["client__code", "number", "name"]

    def __str__(self):
        return f"{self.number or self.pk} {self.name}".strip()

    def clean(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "End date is before the start date."})


class Site(Timestamped):
    """A site belongs to the client (the asset owner); any of the client's contracts may cover it."""

    client = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="sites")
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=40)
    address = models.TextField(blank=True)
    access_notes = models.TextField(blank=True)
    level1_name = models.CharField(max_length=60, default="Building")
    level2_name = models.CharField(max_length=60, blank=True, default="Level")
    level3_name = models.CharField(max_length=60, blank=True, default="Area")
    level4_name = models.CharField(max_length=60, blank=True, default="Room")
    capture_blank_levels = models.BooleanField(
        "Capture blank location levels", default=False, db_default=False,
        help_text="When on, an asset whose location has a blank level this site uses is listed under Capture next "
                  "visit and the round workbook shades the blank level cell.")
    ref_prefix = models.CharField(
        max_length=10, blank=True, help_text="New assets on this site get the site asset ref prefix + number.")
    next_ref_number = models.PositiveIntegerField(
        default=1, validators=[MinValueValidator(1)], help_text="The number the next site asset ref takes.")

    class Meta:
        ordering = ["client_id", "code"]
        constraints = [models.UniqueConstraint(fields=["client", "code"], name="uniq_site_code_per_client")]

    def __str__(self):
        return f"{self.code} {self.name}"

    def level_names(self):
        """The four location level names; a blank name means the level is unused on this site."""
        return [self.level1_name, self.level2_name, self.level3_name, self.level4_name]

    def clean(self):
        if not (self.level1_name or "").strip():
            raise ValidationError({"level1_name": "The first location level must have a name."})
        names = [(n or "").strip() for n in self.level_names()]
        if any(not names[i] and names[i + 1] for i in range(3)):
            raise ValidationError("Level names are filled left to right with no gaps.")


class Location(Timestamped):
    """Four levels (spec 5). Level 1 is required; levels 2-4 are filled left to right, never NULL."""

    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name="locations")
    level1 = models.CharField(max_length=100)
    level2 = models.CharField(max_length=100, blank=True, default="")
    level3 = models.CharField(max_length=100, blank=True, default="")
    level4 = models.CharField(max_length=100, blank=True, default="")

    class Meta:
        ordering = ["site_id", "level1", "level2", "level3", "level4"]
        constraints = [
            models.UniqueConstraint(
                fields=["site", "level1", "level2", "level3", "level4"], name="uniq_location_per_site"
            )
        ]

    def __str__(self):
        return " / ".join(self.path())

    def path(self):
        """The filled levels, level 1 first."""
        return tuple(p for p in (self.level1, self.level2, self.level3, self.level4) if p)

    def clean(self):
        blank_seen = False
        for i, value in enumerate([self.level1, self.level2, self.level3, self.level4], start=1):
            if not value:
                blank_seen = True
            elif blank_seen:
                raise ValidationError(
                    f"Location levels are filled left to right with no gaps (level {i} follows a blank level)."
                )


class ClassGroup(Timestamped):
    """A node of the class tree (spec 5a.1). A top-level group is a subsystem."""

    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="children"
    )
    name = models.CharField(max_length=100)
    order = models.IntegerField(default=0)

    class Meta:
        ordering = ["order", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["name"], condition=models.Q(parent__isnull=True), name="uniq_group_name_top_level"
            ),
            models.UniqueConstraint(fields=["parent", "name"], name="uniq_group_name_per_parent"),
        ]

    def __str__(self):
        return self.name

    def ancestors(self):
        """Parents from the root down to this group's parent."""
        out, seen, node = [], {self.pk}, self.parent
        while node is not None and node.pk not in seen:
            out.append(node)
            seen.add(node.pk)
            node = node.parent
        return out[::-1]

    @property
    def root(self):
        chain = self.ancestors()
        return chain[0] if chain else self

    def descendant_ids(self):
        """Ids of every group below this one, not itself."""
        found, frontier = set(), [self.pk]
        while frontier:
            kids = set(ClassGroup.objects.filter(parent_id__in=frontier).values_list("pk", flat=True)) - found
            found |= kids
            frontier = list(kids)
        return found

    def path(self):
        return " / ".join([g.name for g in self.ancestors()] + [self.name])

    def clean(self):
        if self.parent_id and self.pk and (self.parent_id == self.pk or self.parent_id in self.descendant_ids()):
            raise ValidationError({"parent": "That parent would make a loop in the class tree."})


class Frequency(Timestamped):
    code = models.CharField(max_length=20, unique=True)
    months = models.PositiveIntegerField()

    class Meta:
        ordering = ["months"]
        verbose_name_plural = "frequencies"

    def __str__(self):
        return self.code


class AssetClass(Timestamped):
    group = models.ForeignKey(ClassGroup, on_delete=models.PROTECT, related_name="asset_classes")
    name = models.CharField(max_length=150)
    requires_barcode = models.BooleanField(default=False)
    container = models.BooleanField(
        default=False, help_text="Racks, cabinets and enclosures that hold other assets. A container needs a barcode."
    )
    billable = models.BooleanField(default=True)
    rate_variant_required = models.BooleanField(default=False)

    class Meta:
        ordering = ["group__name", "name"]
        verbose_name_plural = "asset classes"
        constraints = [models.UniqueConstraint(fields=["group", "name"], name="uniq_class_per_group")]

    def __str__(self):
        """`<subsystem> / <class>` so every admin select names the subsystem (4a5-1f); screens use `.name`."""
        return f"{self.group.root.name} / {self.name}"

    @property
    def subsystem(self):
        """The top-level group of this class (read-only)."""
        return self.group.root

    @property
    def alias_list(self):
        """The alias texts, in a stable order (read-only; edit them as AssetClassAlias rows)."""
        return sorted(self.aliases.values_list("alias", flat=True))


def _alias_clash(alias, own_table_qs, name_qs, exclude_pk=None):
    """Rule 5: an alias is unique in its table (case-insensitive, trimmed) and never equals a name."""
    clash = name_qs.filter(name__iexact=alias).first()
    if clash is not None:
        return f"'{alias}' is already a name or alias of {clash.name}."
    others = own_table_qs.filter(alias__iexact=alias)
    if exclude_pk:
        others = others.exclude(pk=exclude_pk)
    other = others.first()
    if other is not None:
        return f"'{alias}' is already a name or alias of {other.owner_name}."
    return None


class AssetClassAlias(Timestamped):
    """Alternative names for a class, used when matching imported text (spec 5, integrity rule 5)."""

    asset_class = models.ForeignKey(AssetClass, on_delete=models.CASCADE, related_name="aliases")
    alias = models.CharField(max_length=150)

    class Meta:
        ordering = ["alias"]
        verbose_name_plural = "asset class aliases"
        constraints = [models.UniqueConstraint(Lower(Trim("alias")), name="uniq_asset_class_alias")]

    def __str__(self):
        return self.alias

    @property
    def owner_name(self):
        return self.asset_class.name

    def clean(self):
        self.alias = (self.alias or "").strip()
        if not self.alias:
            raise ValidationError({"alias": "An alias cannot be blank."})
        message = _alias_clash(self.alias, AssetClassAlias.objects.select_related("asset_class"),
                               AssetClass.objects.all(), self.pk)
        if message:
            raise ValidationError({"alias": message})

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)


class ClassPairAlias(Timestamped):
    """An imported (subsystem text, class text) pair that means a class (stage 4a11 B2). Keyed on the pair, so
    'Other' under one subsystem never remaps 'Other' elsewhere; a pair alias wins over a global AssetClassAlias.
    An empty subsystem text is a pair too (rows whose subsystem is blank)."""

    asset_class = models.ForeignKey(AssetClass, on_delete=models.CASCADE, related_name="pair_aliases")
    subsystem_text = models.CharField(max_length=150, blank=True, default="")
    class_text = models.CharField(max_length=150)

    class Meta:
        ordering = ["subsystem_text", "class_text"]
        constraints = [models.UniqueConstraint(Lower(Trim("subsystem_text")), Lower(Trim("class_text")),
                                               name="uniq_class_pair_alias")]

    def __str__(self):
        return f"{self.subsystem_text or '(no subsystem)'} / {self.class_text}"

    def clean(self):
        self.subsystem_text = " ".join((self.subsystem_text or "").split())
        self.class_text = " ".join((self.class_text or "").split())
        if not self.class_text:
            raise ValidationError({"class_text": "A class alias cannot be blank."})
        clash = ClassPairAlias.objects.filter(subsystem_text__iexact=self.subsystem_text,
                                              class_text__iexact=self.class_text).exclude(pk=self.pk).first()
        if clash is not None:
            raise ValidationError(f"'{self}' is already an alias of {clash.asset_class.name}.")

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)


class ClientClassCode(Timestamped):
    """The client's own classification code for a subsystem/group or a class (spec 5a, ClientClassCode).

    Configuration, not evidence: it goes with its client (CASCADE; brief 9a.7)."""

    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="class_codes")
    class_group = models.ForeignKey(ClassGroup, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    asset_class = models.ForeignKey(AssetClass, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=60)
    barcode_required = models.BooleanField(
        default=False, help_text="Assets of this class (or group) must carry a barcode (register import, brief 12).")
    make_required = models.BooleanField(default=False, help_text="Assets of this class (or group) must have a make.")
    model_required = models.BooleanField(default=False, help_text="Assets of this class (or group) must have a model.")
    serial_required = models.BooleanField(default=False, help_text="Assets of this class (or group) must have a serial.")
    is_group = models.BooleanField(default=False, help_text="The client's classification marks this code as a group.")

    class Meta:
        ordering = ["client__code", "code"]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(class_group__isnull=False, asset_class__isnull=True)
                           | models.Q(class_group__isnull=True, asset_class__isnull=False)),
                name="client_class_code_one_target",
                violation_error_message="Choose either a class group or an asset class, not both and not neither.",
            ),
            models.UniqueConstraint(
                fields=["client", "class_group"], condition=models.Q(class_group__isnull=False),
                name="uniq_client_class_group_code",
                violation_error_message="This client already has a code for that class group.",
            ),
            models.UniqueConstraint(
                fields=["client", "asset_class"], condition=models.Q(asset_class__isnull=False),
                name="uniq_client_asset_class_code",
                violation_error_message="This client already has a code for that asset class.",
            ),
        ]

    def __str__(self):
        return f"{self.client.code} {self.asset_class or self.class_group}: {self.code}"


class Manufacturer(Timestamped):
    name = models.CharField(max_length=150, unique=True)
    needs_review = models.BooleanField(
        default=False, help_text="Set when an import added this make; cleared by Mark reviewed.")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def alias_list(self):
        """The alias texts, in a stable order (read-only; edit them as ManufacturerAlias rows)."""
        return sorted(self.aliases.values_list("alias", flat=True))


class ManufacturerAlias(Timestamped):
    """Alternative names for a manufacturer (spec 5, integrity rule 5)."""

    manufacturer = models.ForeignKey(Manufacturer, on_delete=models.CASCADE, related_name="aliases")
    alias = models.CharField(max_length=150)

    class Meta:
        ordering = ["alias"]
        verbose_name_plural = "manufacturer aliases"
        constraints = [models.UniqueConstraint(Lower(Trim("alias")), name="uniq_manufacturer_alias")]

    def __str__(self):
        return self.alias

    @property
    def owner_name(self):
        return self.manufacturer.name

    def clean(self):
        self.alias = (self.alias or "").strip()
        if not self.alias:
            raise ValidationError({"alias": "An alias cannot be blank."})
        message = _alias_clash(self.alias, ManufacturerAlias.objects.select_related("manufacturer"),
                               Manufacturer.objects.all(), self.pk)
        if message:
            raise ValidationError({"alias": message})

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)


class Technician(Timestamped):
    initials = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=150)

    class Meta:
        ordering = ["initials"]

    def __str__(self):
        return f"{self.initials} {self.name}"


class ValueListGroup(Timestamped):
    """A folder for value lists; no behaviour (spec 7a.2)."""

    name = models.CharField(max_length=100, unique=True)
    order = models.IntegerField(default=0)

    class Meta:
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


KEY_VALIDATOR = RegexValidator(
    r"^[a-z0-9]+(?:[-_][a-z0-9]+)*$", "Use lower-case letters and digits, joined by single - or _."
)


class ValueList(Timestamped):
    group = models.ForeignKey(ValueListGroup, on_delete=models.PROTECT, related_name="lists")
    key = models.CharField(max_length=60, unique=True, validators=[KEY_VALIDATOR])
    name = models.CharField(max_length=100)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["group__order", "group__name", "name"]

    def __str__(self):
        return self.name

    def current_items(self, at=None):
        """Item values, in order, that were not retired at `at` (now when None)."""
        at = at or timezone.now()
        return [
            i.value for i in self.items.order_by("order", "id")
            if i.retired_at is None or i.retired_at > at
        ]


class ValueListItem(Timestamped):
    value_list = models.ForeignKey(ValueList, on_delete=models.CASCADE, related_name="items")
    value = models.CharField(max_length=200)
    order = models.IntegerField(default=0)
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["value_list_id", "order", "id"]
        constraints = [models.UniqueConstraint(fields=["value_list", "value"], name="uniq_item_per_list")]

    def __str__(self):
        return self.value

    def delete(self, *args, **kwargs):
        raise ValidationError("Items are never deleted. Set retired_at to retire the item.")


SITE_REF_ONE = "Only one field can be the site asset ref."
SITE_REF_TEXT = "The site asset ref must be a text field for every class."
# 4a12 A1: which assets a field flagged `Capture on site when blank` asks for
CAPTURE_EVERY, CAPTURE_REQUIRED = "every", "required"
CAPTURE_RULES = [(CAPTURE_EVERY, "for every class it applies to"),
                 (CAPTURE_REQUIRED, "only where the client class code requires it")]
# The roles the client class code rows can require (barcode, make, model, serial required ticks)
CAPTURE_REQUIRED_ROLES = ("barcode", "manufacturer", "model", "serial")
CAPTURE_REQUIRED_WHY = ("Only where the client class code requires it needs a field with the role barcode, "
                        "manufacturer, model or serial: the class code rows only tick those four details.")
DEFAULT_CAPTURE_MISSING_TEXT = "Missing: capture on site"


class Field(Timestamped):
    """A recorded attribute of assets, from the global field library (spec 5a.3)."""

    class Type(models.TextChoices):
        TEXT = "text", "Text"
        NUMBER = "number", "Number"
        DATE = "date", "Date"
        YESNO = "yesno", "Yes / no"
        LIST = "list", "List"

    class Role(models.TextChoices):
        NONE = "", "(no role)"
        DESCRIPTION = "description", "Description"
        MANUFACTURER = "manufacturer", "Manufacturer"
        MODEL = "model", "Model"
        SERIAL = "serial", "Serial"
        BARCODE = "barcode", "Barcode"
        CONDITION = "condition", "Condition"
        NOTES = "notes", "Notes"
        CLIENT_ASSET_ID = "client_asset_id", "Client asset ID"
        SITE_REF = "site_ref", "Site asset ref"

    class Audience(models.TextChoices):
        CUSTOMER = "customer", "Customer"
        INTERNAL = "internal", "Internal"

    key = models.CharField(max_length=60, unique=True, validators=[KEY_VALIDATOR])
    label = models.CharField(max_length=100)
    type = models.CharField(max_length=10, choices=Type.choices, default=Type.TEXT)
    value_list = models.ForeignKey(ValueList, null=True, blank=True, on_delete=models.PROTECT, related_name="fields")
    role = models.CharField(max_length=20, choices=Role.choices, blank=True, default="")
    applies_to_groups = models.ManyToManyField(ClassGroup, blank=True, related_name="fields")
    applies_to_classes = models.ManyToManyField(AssetClass, blank=True, related_name="fields")
    unique = models.BooleanField(default=False, help_text="No two active assets of one client may share a value.")
    audience = models.CharField(
        max_length=10, choices=Audience.choices, blank=False,
        error_messages={"blank": "Choose who sees this field: customer or internal.",
                        "null": "Choose who sees this field: customer or internal."},
        help_text="Customer fields appear on customer reports; internal fields stay inside the company.",
    )
    active = models.BooleanField(default=True)
    order = models.IntegerField(default=0)
    help_text = models.TextField(blank=True)
    capture_on_site = models.BooleanField(
        default=False, db_default=False, help_text="When this is blank for an asset it applies to, the asset is listed under Capture "
        "next visit and the round workbook asks the technician for it.")
    capture_rule = models.CharField(
        max_length=10, choices=CAPTURE_RULES, default=CAPTURE_EVERY, db_default=CAPTURE_EVERY,
        help_text="Which assets are asked for it: every class the field applies to, or only where the client class "
                  "code requires it (barcode, make, model and serial fields only).")

    class Meta:
        ordering = ["order", "key"]
        constraints = [
            models.UniqueConstraint(
                fields=["role"], condition=models.Q(active=True) & ~models.Q(role=""), name="one_active_field_per_role"
            ),
            models.CheckConstraint(
                condition=models.Q(audience__in=["customer", "internal"]), name="field_audience_chosen",
                violation_error_message="Choose who sees this field: customer or internal.",
            ),
        ]

    def __str__(self):
        return self.label

    def clean(self):
        if self.capture_rule == CAPTURE_REQUIRED and self.role not in CAPTURE_REQUIRED_ROLES:
            raise ValidationError({"capture_rule": CAPTURE_REQUIRED_WHY})
        is_list = self.type == self.Type.LIST
        if is_list and not self.value_list_id and self.role != self.Role.MANUFACTURER:
            raise ValidationError({"value_list": "A list field needs a value list."})
        if not is_list and self.value_list_id:
            raise ValidationError({"value_list": "Only list fields have a value list."})
        if self.role == self.Role.SITE_REF:
            if self.active and Field.objects.filter(active=True, role=self.Role.SITE_REF).exclude(pk=self.pk).exists():
                raise ValidationError(SITE_REF_ONE)
            restricted = self.pk and (self.applies_to_groups.exists() or self.applies_to_classes.exists())
            if self.type != self.Type.TEXT or restricted:
                raise ValidationError(SITE_REF_TEXT)

    def applies_to(self, asset_class):
        """True when unrestricted, or the class is named, or its group or any ancestor is named."""
        if not self.pk:
            return True
        group_ids = set(self.applies_to_groups.values_list("pk", flat=True))
        class_ids = set(self.applies_to_classes.values_list("pk", flat=True))
        if not group_ids and not class_ids:
            return True
        if asset_class.pk in class_ids:
            return True
        chain = {g.pk for g in asset_class.group.ancestors()} | {asset_class.group_id}
        return bool(chain & group_ids)


ASSET_REF_SEQUENCE = "core_asset_ref_seq"
asset_ref_validator = RegexValidator(r"^A\d{6}$", "Asset ref is the letter A and 6 digits.")


def next_asset_ref():
    """Issue the next asset ref from a database sequence: never reused, even after a delete."""
    with connection.cursor() as cur:
        cur.execute("SELECT nextval(%s)", [ASSET_REF_SEQUENCE])
        return "A%06d" % cur.fetchone()[0]


def next_asset_refs(count):
    """`count` refs taken as one block from the sequence (the numbers `next_asset_ref` would issue one by one)."""
    if count <= 0:
        return []
    with connection.cursor() as cur:
        cur.execute("SELECT nextval(%s) FROM generate_series(1, %s)", [ASSET_REF_SEQUENCE, count])
        numbers = sorted(row[0] for row in cur.fetchall())
    return ["A%06d" % n for n in numbers]


class Asset(Timestamped):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        REMOVED = "removed", "Removed"
        REPLACED = "replaced", "Replaced"

    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name="assets")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="assets")
    asset_class = models.ForeignKey(AssetClass, on_delete=models.PROTECT, related_name="assets")
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children",
        help_text="The container this asset is in.",
    )
    values = models.JSONField(default=dict, blank=True, help_text="Field values keyed by field key.")
    rate_variant = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    replaced_by = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="replaces"
    )
    asset_ref = models.CharField(
        max_length=7, unique=True, blank=True, editable=False, validators=[asset_ref_validator]
    )

    class Meta:
        ordering = ["asset_ref"]

    def __str__(self):
        return f"{self.asset_ref} {self.value('description')}".strip()

    def value(self, role):
        """The value of the active field with this role, or "" when unset."""
        keys = self.__dict__.get("_role_keys")  # set by a list that resolved the roles once (fields.role_keys)
        if keys is None:
            from .fields import field_for_role

            field = field_for_role(role)
            key = field.key if field else None
        else:
            key = keys.get(role)
        if key is None:
            return ""
        v = (self.values or {}).get(key, "")
        return "" if v is None else v

    def _chain_reaches_self(self, node):
        """True when walking up from `node` through parents reaches this asset."""
        seen = set()
        while node is not None and node.pk not in seen:
            if self.pk is not None and node.pk == self.pk:
                return True
            seen.add(node.pk)
            node = node.parent
        return False

    def clean(self):
        from .fields import active_field_keys, clean_values

        if self.location_id and self.site_id and self.location.site_id != self.site_id:
            raise ValidationError({"location": "The location belongs to a different site."})
        if not (self.asset_class_id and self.site_id):
            return
        active = active_field_keys()
        stored = dict(self.values or {})
        checked = {k: v for k, v in stored.items() if k in active}
        kept = {k: v for k, v in stored.items() if k not in active}  # retired fields keep their values
        self.values = {
            **kept,
            **clean_values(
                self.asset_class, checked, client_id=self.site.client_id, asset_id=self.pk, site_id=self.site_id),
        }
        if self.asset_class.container and not str(self.value("barcode")).strip():
            raise ValidationError("A container needs a barcode.")
        if self.parent_id:
            parent, problem = self.parent, None
            if parent.status != self.Status.ACTIVE:
                problem = "The parent is not active."
            elif not parent.asset_class.container:
                problem = "The parent is not a container."
            elif parent.site_id != self.site_id:
                problem = "The parent is on another site."
            elif self._chain_reaches_self(parent):
                problem = "That parent would make a loop."
            if problem:
                raise ValidationError({"parent": problem})

    def save(self, *args, **kwargs):
        if not self.asset_ref:
            self.asset_ref = next_asset_ref()
        if self.pk is None and self.site_id:
            self._assign_site_ref()
        super().save(*args, **kwargs)

    def _assign_site_ref(self):
        """A new asset with a blank site ref takes the site's prefix + next number (stage 4a5-1 brief 1.3, 7.7)."""
        from django.db import transaction

        from .fields import field_for_role

        field = field_for_role(Field.Role.SITE_REF)
        if field is None or str((self.values or {}).get(field.key) or "").strip():
            return
        with transaction.atomic():
            site = Site.objects.select_for_update().get(pk=self.site_id)
            if not site.ref_prefix:
                return
            taken = {
                str(v).lower() for v in Asset.objects.filter(site_id=site.pk, status=Asset.Status.ACTIVE)
                .values_list(f"values__{field.key}", flat=True) if v}
            number = site.next_ref_number
            while f"{site.ref_prefix}{number}".lower() in taken:
                number += 1  # a ref typed in by hand is never issued again
            self.values = {**(self.values or {}), field.key: f"{site.ref_prefix}{number}"}
            Site.objects.filter(pk=site.pk).update(next_ref_number=number + 1)


class Round(Timestamped):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        ISSUED = "issued", "Issued"
        RETURNED = "returned", "Returned"
        APPROVED = "approved", "Approved"
        CLOSED = "closed", "Closed"

    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name="rounds")
    contract = models.ForeignKey(Contract, on_delete=models.PROTECT, related_name="rounds")
    period_label = models.CharField(max_length=60)
    frequencies = models.ManyToManyField(Frequency, related_name="rounds", blank=True)
    planned_start = models.DateField(null=True, blank=True)
    planned_end = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLANNED)

    class Meta:
        ordering = ["site_id", "period_label"]

    def __str__(self):
        return f"{self.site.code} {self.contract.number or self.contract_id} {self.period_label}"

    def clean(self):
        if self.site_id and self.contract_id and self.contract.client_id != self.site.client_id:
            raise ValidationError({"contract": "The contract belongs to a different client than the site."})


MAX_SCALE_LEVELS = 5
SCALE_SIZE_MESSAGE = "A severity scale has at most 5 levels."


class SeverityScale(Timestamped):
    """A contract's scale, or (contract NULL, is_preset) a shipped read-only preset (spec 8a)."""

    name = models.CharField(max_length=150)
    contract = models.OneToOneField(
        Contract, null=True, blank=True, on_delete=models.CASCADE, related_name="severity_scale"
    )
    source_preset = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="copies"
    )
    is_preset = models.BooleanField(default=False)

    class Meta:
        ordering = ["-is_preset", "name"]

    def __str__(self):
        return self.name

    def clean(self):
        if self.is_preset and self.contract_id:
            raise ValidationError("A preset scale belongs to no contract.")
        if self.pk and self.levels.count() > MAX_SCALE_LEVELS:
            raise ValidationError(SCALE_SIZE_MESSAGE)


class SeverityLevel(Timestamped):
    scale = models.ForeignKey(SeverityScale, on_delete=models.CASCADE, related_name="levels")
    rank = models.PositiveSmallIntegerField(help_text="Priority rank: 1 (most urgent) to 5. Ranks may skip.")
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    target_response_hours = models.PositiveIntegerField(null=True, blank=True)
    colour = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ["scale_id", "rank"]
        constraints = [
            models.UniqueConstraint(fields=["scale", "rank"], name="uniq_level_rank_per_scale"),
            models.CheckConstraint(condition=models.Q(rank__gte=1, rank__lte=5), name="severity_rank_1_to_5"),
        ]

    def clean(self):
        if self.rank is not None and not 1 <= self.rank <= 5:
            raise ValidationError({"rank": "Priority rank must be 1 (most urgent) to 5."})
        if self.scale_id and not self.pk and self.scale.levels.count() >= MAX_SCALE_LEVELS:
            raise ValidationError(SCALE_SIZE_MESSAGE)

    def __str__(self):
        return f"{self.scale.name}: {self.name}"


class Defect(Timestamped):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        QUOTED = "quoted", "Quoted"
        APPROVED = "approved", "Approved"
        RECTIFIED = "rectified", "Rectified"
        CLOSED = "closed", "Closed"

    asset = models.ForeignKey(Asset, null=True, blank=True, on_delete=models.PROTECT, related_name="defects")
    location = models.ForeignKey(
        Location, null=True, blank=True, on_delete=models.PROTECT, related_name="defects"
    )
    round = models.ForeignKey(Round, null=True, blank=True, on_delete=models.PROTECT, related_name="defects")
    description = models.TextField()
    severity = models.ForeignKey(SeverityLevel, on_delete=models.PROTECT, related_name="defects")
    category = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    needs_inspection = models.BooleanField(default=False)
    material_required = models.TextField(blank=True)
    labour_required = models.TextField(blank=True)
    plant_required = models.TextField(blank=True)
    rectified_on = models.DateField(null=True, blank=True)
    rectified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    rectified_note = models.TextField(blank=True)
    closed_on = models.DateField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    closed_by_round = models.ForeignKey(Round, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    closed_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def number(self):
        """The defect number users see: D<id> (stage 4a9 B6)."""
        return f"D{self.pk}"

    def __str__(self):
        return f"Defect {self.number}: {self.description[:40]}"

    def clean(self):
        if not self.asset_id and not self.location_id:
            raise ValidationError("A defect needs an asset, or a location when the asset is unknown.")
        asset_site = self.asset.site_id if self.asset_id else None
        location_site = self.location.site_id if self.location_id else None
        round_site = self.round.site_id if self.round_id else None
        own = asset_site or location_site
        if (asset_site and location_site and asset_site != location_site) or (round_site and own and round_site != own):
            raise ValidationError("A defect's asset, location and round must be on one site.")


class HelpTopic(Timestamped):
    """Rebuilt from the guide headings by `manage.py sync_help`; never edited by hand."""

    key = models.CharField(max_length=200, unique=True)
    page = models.CharField(max_length=100)
    anchor = models.CharField(max_length=200)
    title = models.CharField(max_length=300)

    class Meta:
        ordering = ["key"]

    def __str__(self):
        return self.key


class AuditEntry(Timestamped):
    class Action(models.TextChoices):
        CREATE = "create", "Create"
        UPDATE = "update", "Update"
        DELETE = "delete", "Delete"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    at = models.DateTimeField(auto_now_add=True)
    action = models.CharField(max_length=10, choices=Action.choices)
    model = models.CharField(max_length=120)
    object_id = models.CharField(max_length=64)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)

    class Meta:
        ordering = ["-at", "-id"]
        verbose_name_plural = "audit entries"
        indexes = [models.Index(fields=["model", "object_id"])]

    def __str__(self):
        return f"{self.at:%Y-%m-%d %H:%M} {self.action} {self.model}#{self.object_id}"


class UserProfile(Timestamped):
    TEXT_SIZES = [("s", "Small"), ("m", "Normal"), ("l", "Large")]
    DENSITIES = [("comfortable", "Comfortable"), ("compact", "Compact")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    help_mode = models.BooleanField(default=False)
    text_size = models.CharField(max_length=1, choices=TEXT_SIZES, default="m")
    density = models.CharField(max_length=12, choices=DENSITIES, default="comfortable")

    def __str__(self):
        return f"Profile of {self.user}"


class GridPreference(Timestamped):
    """A user's chosen columns (keys, in order) for one list screen (spec 11c rule 7)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="grid_preferences")
    screen_key = models.CharField(max_length=80)
    columns = models.JSONField(default=list)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "screen_key"], name="uniq_grid_pref_per_user_screen")]

    def __str__(self):
        return f"{self.user} {self.screen_key}"


class CompanyDetails(Timestamped):
    """The one record of the company running this install (stage 4b-1 section 2.9). Always pk 1; use load()."""

    name = models.CharField(max_length=200, blank=True)
    abn = models.CharField("ABN", max_length=30, blank=True)
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    email = models.EmailField(blank=True)
    logo = models.FileField(
        upload_to="company/", blank=True,
        validators=[FileExtensionValidator(["png", "jpg", "jpeg", "gif", "webp"],
                                           message="The logo must be a PNG, JPG, GIF or WebP image.")],
    )
    quote_prefix = models.CharField(max_length=10, default="Q-", blank=True)
    quote_validity_days = models.PositiveIntegerField(default=30, validators=[MinValueValidator(1)])
    capture_missing_text = models.CharField(
        "Missing-detail comment", max_length=200, default=DEFAULT_CAPTURE_MISSING_TEXT,
        db_default=DEFAULT_CAPTURE_MISSING_TEXT, blank=True,
        help_text="The comment on a shaded cell in the round workbook: a detail to capture on site.")

    class Meta:
        verbose_name = "company details"
        verbose_name_plural = "company details"

    def __str__(self):
        return self.name or "Company details"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("The company details cannot be deleted; clear the fields instead.")

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]
