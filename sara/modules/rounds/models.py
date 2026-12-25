from django.db import models

from sara.core.models import Timestamped


class SheetTemplate(Timestamped):
    contract = models.ForeignKey("core.Contract", on_delete=models.CASCADE, related_name="sheet_templates")
    name = models.CharField(max_length=150)
    version = models.PositiveIntegerField(default=1)
    active = models.BooleanField(default=False)

    class Meta:
        ordering = ["contract_id", "name", "version"]
        constraints = [
            models.UniqueConstraint(
                fields=["contract"], condition=models.Q(active=True), name="one_active_template_per_contract"
            )
        ]

    def __str__(self):
        return f"{self.name} v{self.version}"


class TemplateField(Timestamped):
    class Key(models.TextChoices):
        BUILDING = "building", "Building"
        LEVEL = "level", "Level"
        AREA = "area", "Area"
        SUBSYSTEM = "subsystem", "Subsystem"
        ASSET_CLASS = "asset_class", "Asset class"
        DESCRIPTION = "description", "Description"
        MANUFACTURER = "manufacturer", "Manufacturer"
        MODEL = "model", "Model"
        SERIAL = "serial", "Serial"
        BARCODE = "barcode", "Barcode"
        RATE_VARIANT = "rate_variant", "Rate variant"
        RESULT = "result", "Result"
        CONDITION = "condition", "Condition"
        DEFECT_DESCRIPTION = "defect_description", "Defect description"
        DEFECT_SEVERITY = "defect_severity", "Defect severity"
        NOTES = "notes", "Notes"
        TECH_INITIALS = "tech_initials", "Tech initials"
        DATE_SERVICED = "date_serviced", "Date serviced"

    template = models.ForeignKey(SheetTemplate, on_delete=models.CASCADE, related_name="fields")
    key = models.CharField(max_length=30, choices=Key.choices)
    label = models.CharField(max_length=100)
    order = models.PositiveIntegerField(default=0)
    hidden = models.BooleanField(default=False)
    required = models.BooleanField(default=False)

    class Meta:
        ordering = ["template_id", "order"]
        constraints = [models.UniqueConstraint(fields=["template", "key"], name="uniq_field_key_per_template")]

    def __str__(self):
        return f"{self.key} ({self.label})"


class WorkbookCopy(Timestamped):
    class Status(models.TextChoices):
        ISSUED = "issued", "Issued"
        RETURNED = "returned", "Returned"
        IMPORTED = "imported", "Imported"
        VOID = "void", "Void"

    round = models.ForeignKey("core.Round", on_delete=models.CASCADE, related_name="copies")
    copy_number = models.PositiveIntegerField()
    technicians = models.ManyToManyField("core.Technician", related_name="copies", blank=True)
    allocation = models.JSONField(default=dict, blank=True)
    version = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ISSUED)

    class Meta:
        ordering = ["round_id", "copy_number"]
        verbose_name_plural = "workbook copies"
        constraints = [models.UniqueConstraint(fields=["round", "copy_number"], name="uniq_copy_number_per_round")]

    def __str__(self):
        return f"{self.round} copy {self.copy_number}"


class CopyAsset(Timestamped):
    copy = models.ForeignKey(WorkbookCopy, on_delete=models.CASCADE, related_name="copy_assets")
    asset = models.ForeignKey("core.Asset", on_delete=models.CASCADE, related_name="copy_assets")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["copy", "asset"], name="uniq_asset_per_copy")]

    def __str__(self):
        return f"{self.copy} / {self.asset}"
