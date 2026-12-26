from django.core.exceptions import ValidationError
from django.db import models

from sara.core.models import Timestamped

from .overlap import groups_related, ranges_intersect, scopes_intersect


class WorkOrderRule(Timestamped):
    class BillingMode(models.TextChoices):
        PER_ASSET = "per_asset", "Per asset"
        FIXED_PER_ROUND = "fixed_per_round", "Fixed amount per round"

    contract = models.ForeignKey("core.Contract", on_delete=models.PROTECT, related_name="work_order_rules")
    site = models.ForeignKey("core.Site", on_delete=models.PROTECT, related_name="work_order_rules")
    class_group = models.ForeignKey("core.ClassGroup", on_delete=models.PROTECT, related_name="work_order_rules")
    frequency = models.ForeignKey("core.Frequency", on_delete=models.PROTECT, related_name="work_order_rules")
    scope_level1 = models.JSONField(
        default=list, blank=True, help_text="Level 1 location values this rule covers. Empty means the whole site."
    )
    scope_level2 = models.CharField(
        max_length=100, blank=True, default="", help_text="Only with exactly one level 1 value."
    )
    client_wo = models.CharField("client work order", max_length=100, blank=True)
    contractor_wo = models.CharField("contractor work order", max_length=100, blank=True)
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True, help_text="Blank means open-ended.")
    billable = models.BooleanField(default=True)
    billing_mode = models.CharField(max_length=20, choices=BillingMode.choices, default=BillingMode.PER_ASSET)
    fixed_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["site_id", "class_group__name", "frequency__months", "valid_from"]

    def __str__(self):
        return f"Rule {self.pk}: {self.site} {self.class_group} {self.frequency}"

    def describe(self):
        scope = ", ".join(self.scope_level1) or "whole site"
        if self.scope_level2:
            scope += f" {self.scope_level2}"
        end = self.valid_to or "open"
        wo = f" client WO {self.client_wo}" if self.client_wo else ""
        return f"rule #{self.pk} ({self.class_group} {self.frequency}, {scope}, {self.valid_from} to {end}{wo})"

    def overlapping(self):
        """Other rules on the same site and frequency whose group is this group, an ancestor or a
        descendant of it, with intersecting dates and scope (spec 6.3)."""
        others = WorkOrderRule.objects.filter(
            site_id=self.site_id, frequency_id=self.frequency_id
        ).select_related("class_group")
        if self.pk:
            others = others.exclude(pk=self.pk)
        mine = self.class_group
        my_ancestors = {g.pk for g in mine.ancestors()}
        return [
            o for o in others
            if groups_related(mine.pk, my_ancestors, o.class_group_id, {g.pk for g in o.class_group.ancestors()})
            and ranges_intersect(self.valid_from, self.valid_to, o.valid_from, o.valid_to)
            and scopes_intersect(self.scope_level1, self.scope_level2, o.scope_level1, o.scope_level2)
        ]

    def clean(self):
        errors = {}
        level1 = self.scope_level1
        if not isinstance(level1, list) or not all(isinstance(b, str) and b for b in level1):
            raise ValidationError({"scope_level1": "Must be a list of level 1 location values."})
        if self.scope_level2 and len(level1) != 1:
            errors["scope_level2"] = "A level 2 value can only be set when the rule is scoped to exactly one level 1 value."
        if self.billing_mode == self.BillingMode.FIXED_PER_ROUND and self.fixed_amount is None:
            errors["fixed_amount"] = "A fixed amount is required for fixed per round billing."
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            errors["valid_to"] = "Valid to is before valid from."
        if self.site_id and self.contract_id and self.site.contract_id != self.contract_id:
            errors["site"] = "The site belongs to a different contract."
        if errors:
            raise ValidationError(errors)
        if self.site_id and self.class_group_id and self.frequency_id and self.valid_from:
            clashes = self.overlapping()
            if clashes:
                raise ValidationError(
                    "Overlaps " + "; ".join(c.describe() for c in clashes)
                    + ". Rules for the same site and frequency, and the same class group or one inside the other,"
                    " must not overlap in scope and dates."
                )
