from django.core.exceptions import ValidationError
from django.db import models

from sara.core.models import Timestamped

from .overlap import ranges_intersect, scopes_intersect


class WorkOrderRule(Timestamped):
    class BillingMode(models.TextChoices):
        PER_ASSET = "per_asset", "Per asset"
        FIXED_PER_ROUND = "fixed_per_round", "Fixed amount per round"

    contract = models.ForeignKey("core.Contract", on_delete=models.CASCADE, related_name="work_order_rules")
    site = models.ForeignKey("core.Site", on_delete=models.CASCADE, related_name="work_order_rules")
    subsystem = models.ForeignKey("core.Subsystem", on_delete=models.PROTECT, related_name="work_order_rules")
    frequency = models.ForeignKey("core.Frequency", on_delete=models.PROTECT, related_name="work_order_rules")
    scope_buildings = models.JSONField(
        default=list, blank=True, help_text="Building names this rule covers. Empty means the whole site."
    )
    scope_level = models.CharField(
        max_length=100, blank=True, default="", help_text="Only with exactly one building."
    )
    client_wo = models.CharField("client work order", max_length=100, blank=True)
    contractor_wo = models.CharField("contractor work order", max_length=100, blank=True)
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True, help_text="Blank means open-ended.")
    billable = models.BooleanField(default=True)
    billing_mode = models.CharField(max_length=20, choices=BillingMode.choices, default=BillingMode.PER_ASSET)
    fixed_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["site_id", "subsystem__name", "frequency__months", "valid_from"]

    def __str__(self):
        return f"Rule {self.pk}: {self.site} {self.subsystem} {self.frequency}"

    def describe(self):
        scope = ", ".join(self.scope_buildings) or "whole site"
        if self.scope_level:
            scope += f" level {self.scope_level}"
        end = self.valid_to or "open"
        wo = f" client WO {self.client_wo}" if self.client_wo else ""
        return f"rule #{self.pk} ({self.subsystem} {self.frequency}, {scope}, {self.valid_from} to {end}{wo})"

    def overlapping(self):
        """Other rules with the same site, subsystem and frequency, intersecting dates and scope."""
        others = WorkOrderRule.objects.filter(
            site_id=self.site_id, subsystem_id=self.subsystem_id, frequency_id=self.frequency_id
        )
        if self.pk:
            others = others.exclude(pk=self.pk)
        return [
            o for o in others
            if ranges_intersect(self.valid_from, self.valid_to, o.valid_from, o.valid_to)
            and scopes_intersect(self.scope_buildings, self.scope_level, o.scope_buildings, o.scope_level)
        ]

    def clean(self):
        errors = {}
        buildings = self.scope_buildings
        if not isinstance(buildings, list) or not all(isinstance(b, str) and b for b in buildings):
            raise ValidationError({"scope_buildings": "Must be a list of building names."})
        if self.scope_level and len(buildings) != 1:
            errors["scope_level"] = "A level can only be set when the rule is scoped to exactly one building."
        if self.billing_mode == self.BillingMode.FIXED_PER_ROUND and self.fixed_amount is None:
            errors["fixed_amount"] = "A fixed amount is required for fixed per round billing."
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            errors["valid_to"] = "Valid to is before valid from."
        if self.site_id and self.contract_id and self.site.contract_id != self.contract_id:
            errors["site"] = "The site belongs to a different contract."
        if errors:
            raise ValidationError(errors)
        if self.site_id and self.subsystem_id and self.frequency_id and self.valid_from:
            clashes = self.overlapping()
            if clashes:
                raise ValidationError(
                    "Overlaps " + "; ".join(c.describe() for c in clashes)
                    + ". Rules for the same site, subsystem and frequency must not overlap in scope and dates."
                )
