"""Shared records every module needs (spec 11a.2). Core imports no module."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import connection, models


class Timestamped(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Client(Timestamped):
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=40, unique=True)
    notes = models.TextField(blank=True)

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

    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="contracts")
    name = models.CharField(max_length=200)
    number = models.CharField(max_length=60, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    parts_markup_pct = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    gst_setting = models.CharField(max_length=20, choices=Gst.choices, default=Gst.EXCLUSIVE)
    multi_frequency_rule = models.CharField(
        max_length=20, choices=MultiFrequencyRule.choices, default=MultiFrequencyRule.SUPERSEDE
    )
    require_client_ref = models.BooleanField(default=True)

    class Meta:
        ordering = ["client__code", "number", "name"]

    def __str__(self):
        return f"{self.number or self.pk} {self.name}".strip()

    def clean(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "End date is before the start date."})


class Site(Timestamped):
    contract = models.ForeignKey(Contract, on_delete=models.CASCADE, related_name="sites")
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=40)
    address = models.TextField(blank=True)
    access_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["contract_id", "code"]

    def __str__(self):
        return f"{self.code} {self.name}"


class Location(Timestamped):
    """Three fixed levels in v1 (spec 5). level and area may be blank, never NULL."""

    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="locations")
    building = models.CharField(max_length=100)
    level = models.CharField(max_length=100, blank=True, default="")
    area = models.CharField(max_length=100, blank=True, default="")

    class Meta:
        ordering = ["site_id", "building", "level", "area"]
        constraints = [
            models.UniqueConstraint(
                fields=["site", "building", "level", "area"], name="uniq_location_per_site"
            )
        ]

    def __str__(self):
        return " / ".join(p for p in (self.building, self.level, self.area) if p)


class Subsystem(Timestamped):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Frequency(Timestamped):
    code = models.CharField(max_length=20, unique=True)
    months = models.PositiveIntegerField()

    class Meta:
        ordering = ["months"]
        verbose_name_plural = "frequencies"

    def __str__(self):
        return self.code


class AssetClass(Timestamped):
    subsystem = models.ForeignKey(Subsystem, on_delete=models.PROTECT, related_name="asset_classes")
    name = models.CharField(max_length=150)
    aliases = models.JSONField(default=list, blank=True, help_text="Alternative names, a JSON list of text.")
    requires_barcode = models.BooleanField(default=False)
    billable = models.BooleanField(default=True)
    rate_variant_required = models.BooleanField(default=False)

    class Meta:
        ordering = ["subsystem__name", "name"]
        verbose_name_plural = "asset classes"
        constraints = [
            models.UniqueConstraint(fields=["subsystem", "name"], name="uniq_class_per_subsystem")
        ]

    def __str__(self):
        return self.name

    def clean(self):
        _check_text_list(self.aliases, "aliases")


class Manufacturer(Timestamped):
    name = models.CharField(max_length=150, unique=True)
    aliases = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def clean(self):
        _check_text_list(self.aliases, "aliases")


class Technician(Timestamped):
    initials = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=150)

    class Meta:
        ordering = ["initials"]

    def __str__(self):
        return f"{self.initials} {self.name}"


def _check_text_list(value, field):
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValidationError({field: "Must be a list of text values."})


ASSET_REF_SEQUENCE = "core_asset_ref_seq"
asset_ref_validator = RegexValidator(r"^A\d{6}$", "Asset ref is the letter A and 6 digits.")


def next_asset_ref():
    """Issue the next asset ref from a database sequence: never reused, even after a delete."""
    with connection.cursor() as cur:
        cur.execute("SELECT nextval(%s)", [ASSET_REF_SEQUENCE])
        return "A%06d" % cur.fetchone()[0]


class Asset(Timestamped):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        REMOVED = "removed", "Removed"
        REPLACED = "replaced", "Replaced"

    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="assets")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="assets")
    asset_class = models.ForeignKey(AssetClass, on_delete=models.PROTECT, related_name="assets")
    description = models.CharField(max_length=300, blank=True)
    manufacturer = models.ForeignKey(
        Manufacturer, null=True, blank=True, on_delete=models.SET_NULL, related_name="assets"
    )
    model = models.CharField(max_length=150, blank=True)
    serial = models.CharField(max_length=150, blank=True)
    barcode = models.CharField(max_length=150, blank=True)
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
        return f"{self.asset_ref} {self.description}".strip()

    def clean(self):
        if self.location_id and self.site_id and self.location.site_id != self.site_id:
            raise ValidationError({"location": "The location belongs to a different site."})

    def save(self, *args, **kwargs):
        if not self.asset_ref:
            self.asset_ref = next_asset_ref()
        super().save(*args, **kwargs)


class Round(Timestamped):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        ISSUED = "issued", "Issued"
        RETURNED = "returned", "Returned"
        APPROVED = "approved", "Approved"
        CLOSED = "closed", "Closed"

    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="rounds")
    period_label = models.CharField(max_length=60)
    frequencies = models.ManyToManyField(Frequency, related_name="rounds", blank=True)
    planned_start = models.DateField(null=True, blank=True)
    planned_end = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLANNED)

    class Meta:
        ordering = ["site_id", "period_label"]

    def __str__(self):
        return f"{self.site.code} {self.period_label}"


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


class SeverityLevel(Timestamped):
    scale = models.ForeignKey(SeverityScale, on_delete=models.CASCADE, related_name="levels")
    order = models.PositiveIntegerField()
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    target_response_hours = models.PositiveIntegerField(null=True, blank=True)
    colour = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ["scale_id", "order"]
        constraints = [
            models.UniqueConstraint(fields=["scale", "order"], name="uniq_level_order_per_scale")
        ]

    def __str__(self):
        return f"{self.scale.name}: {self.name}"


class Defect(Timestamped):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        QUOTED = "quoted", "Quoted"
        APPROVED = "approved", "Approved"
        RECTIFIED = "rectified", "Rectified"
        CLOSED = "closed", "Closed"

    asset = models.ForeignKey(Asset, null=True, blank=True, on_delete=models.SET_NULL, related_name="defects")
    location = models.ForeignKey(
        Location, null=True, blank=True, on_delete=models.SET_NULL, related_name="defects"
    )
    round = models.ForeignKey(Round, null=True, blank=True, on_delete=models.SET_NULL, related_name="defects")
    description = models.TextField()
    severity = models.ForeignKey(SeverityLevel, on_delete=models.PROTECT, related_name="defects")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    needs_inspection = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Defect {self.pk}: {self.description[:40]}"

    def clean(self):
        if not self.asset_id and not self.location_id:
            raise ValidationError("A defect needs an asset, or a location when the asset is unknown.")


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


class AuditEntry(models.Model):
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
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    help_mode = models.BooleanField(default=False)

    def __str__(self):
        return f"Profile of {self.user}"
