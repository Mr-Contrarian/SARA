from django.core.exceptions import ValidationError
from django.db import models

from sara.core.models import Timestamped


class RateLine(Timestamped):
    class Kind(models.TextChoices):
        SERVICE = "service", "Service"
        REMEDIAL = "remedial", "Remedial"

    contract = models.ForeignKey("core.Contract", on_delete=models.CASCADE, related_name="rate_lines")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    asset_class = models.ForeignKey("core.AssetClass", on_delete=models.PROTECT, related_name="rate_lines")
    frequency = models.ForeignKey(
        "core.Frequency", null=True, blank=True, on_delete=models.PROTECT, related_name="rate_lines"
    )
    variant = models.CharField(max_length=100, blank=True, default="")
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    description = models.CharField(max_length=300, blank=True)
    sor_code = models.CharField(
        "SOR code", max_length=50, blank=True, default="",
        help_text="Schedule of Rates code the customer uses for this line; copied onto billing lines.")

    class Meta:
        ordering = ["contract_id", "kind", "asset_class__name", "frequency__months", "variant"]
        constraints = [
            models.UniqueConstraint(
                fields=["contract", "kind", "asset_class", "frequency", "variant"],
                nulls_distinct=False, name="uniq_rateline_key",
            )
        ]

    def __str__(self):
        return f"{self.kind} {self.asset_class} {self.frequency or ''} {self.variant}".strip()

    def clean(self):
        if self.kind == self.Kind.SERVICE and not self.frequency_id:
            raise ValidationError({"frequency": "A service rate line needs a frequency."})
        if self.kind == self.Kind.REMEDIAL and self.frequency_id:
            raise ValidationError({"frequency": "A remedial rate line has no frequency."})


class LabourClass(Timestamped):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "labour classes"

    def __str__(self):
        return self.name


class LabourRole(Timestamped):
    labour_class = models.ForeignKey(LabourClass, on_delete=models.CASCADE, related_name="roles")
    name = models.CharField(max_length=100)
    default_rate = models.DecimalField(max_digits=10, decimal_places=2)
    min_charge_hours = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    cost_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["labour_class__name", "name"]
        constraints = [models.UniqueConstraint(fields=["labour_class", "name"], name="uniq_role_per_class")]

    def __str__(self):
        return f"{self.labour_class} > {self.name}"


class WorkType(Timestamped):
    name = models.CharField(max_length=100, unique=True)
    multiplier = models.DecimalField(max_digits=5, decimal_places=2, default=1)

    class Meta:
        ordering = ["multiplier", "name"]

    def __str__(self):
        return self.name


class ContractLabourRate(Timestamped):
    contract = models.ForeignKey("core.Contract", on_delete=models.CASCADE, related_name="labour_rates")
    role = models.ForeignKey(LabourRole, on_delete=models.CASCADE, related_name="contract_rates")
    work_type = models.ForeignKey(
        WorkType, null=True, blank=True, on_delete=models.CASCADE, related_name="contract_rates",
        help_text="Blank means all time bands.",
    )
    explicit_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    rate_override = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["contract", "role", "work_type"], nulls_distinct=False, name="uniq_contract_labour_rate"
            )
        ]

    def __str__(self):
        return f"{self.contract} {self.role} {self.work_type or 'all bands'}"

    def clean(self):
        if (self.explicit_rate is None) == (self.rate_override is None):
            raise ValidationError("Set exactly one of explicit rate and rate override.")
