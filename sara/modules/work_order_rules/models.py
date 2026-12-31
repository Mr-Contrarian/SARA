from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.signals import m2m_changed
from django.dispatch import receiver

from sara.core.locations import is_scope_node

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
    scope_locations = models.ManyToManyField(
        "core.Location", blank=True, related_name="work_order_rules",
        help_text="Scope nodes this rule covers. Blank means the whole site.",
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

    def scope_nodes(self):
        """The rule's scope as Location rows: the pending (not yet saved) links when set, else the saved ones."""
        pending = getattr(self, "_pending_scope", None)
        if pending is not None:
            return list(pending)
        return list(self.scope_locations.all()) if self.pk else []

    def describe(self):
        scope = ", ".join(" / ".join(n.path()) for n in self.scope_nodes()) or "whole site"
        end = self.valid_to or "open"
        wo = f" client WO {self.client_wo}" if self.client_wo else ""
        return f"rule #{self.pk} ({self.class_group} {self.frequency}, {scope}, {self.valid_from} to {end}{wo})"

    def overlapping(self):
        """Other rules on the same site and frequency whose group is this group, an ancestor or a
        descendant of it, with intersecting dates and scope (spec 6.3)."""
        others = WorkOrderRule.objects.filter(
            site_id=self.site_id, frequency_id=self.frequency_id
        ).select_related("class_group", "contract")
        if self.pk:
            others = others.exclude(pk=self.pk)
        mine = self.class_group
        mine_scope = self.scope_nodes()
        my_ancestors = {g.pk for g in mine.ancestors()}
        return [
            o for o in others
            if groups_related(mine.pk, my_ancestors, o.class_group_id, {g.pk for g in o.class_group.ancestors()})
            and ranges_intersect(self.valid_from, self.valid_to, o.valid_from, o.valid_to)
            and scopes_intersect(mine_scope, o.scope_nodes())
        ]

    def clean(self):
        errors = {}
        errors.update(scope_errors(self.site_id, self.scope_nodes()))
        if self.billing_mode == self.BillingMode.FIXED_PER_ROUND and self.fixed_amount is None:
            errors["fixed_amount"] = "A fixed amount is required for fixed per round billing."
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            errors["valid_to"] = "Valid to is before valid from."
        if self.site_id and self.contract_id and self.site.client_id != self.contract.client_id:
            errors["site"] = "The site belongs to a different client than the contract."
        if errors:
            raise ValidationError(errors)
        if self.site_id and self.class_group_id and self.frequency_id and self.valid_from:
            clashes = self.overlapping()
            if clashes:
                raise ValidationError(
                    "Overlaps " + "; ".join(f"{c.contract.name}: {c.describe()}" for c in clashes)
                    + ". Rules for the same site and frequency, and the same class group or one inside the other,"
                    " must not overlap in scope and dates."
                )


def scope_errors(site_id, nodes) -> dict:
    """Rule 3: every link is on the rule's site and is a scope node; links are all level-1 nodes or
    exactly one level-2 node."""
    errors = {}
    for n in nodes:
        if n.site_id != site_id:
            errors["scope_locations"] = f"{n} is not on the rule's site."
            break
        if not is_scope_node(n):
            errors["scope_locations"] = f"{n} is not a scope node (a level 1 or level 2 location)."
            break
    if "scope_locations" not in errors and any(n.level2 for n in nodes):
        if len(nodes) != 1:
            errors["scope_locations"] = "A level 2 scope can only be a single location; otherwise link level 1 locations only."
    return errors


@receiver(m2m_changed, sender=WorkOrderRule.scope_locations.through)
def _check_scope_links(sender, instance, action, pk_set, reverse, **kwargs):
    """Refuse a link to a location that is not a scope node on the rule's site, whatever path adds it."""
    if action != "pre_add" or reverse or not pk_set:
        return
    from sara.core.models import Location

    errs = scope_errors(instance.site_id, list(Location.objects.filter(pk__in=pk_set)))
    if errs:
        raise ValidationError(errs)


class RoundWorkOrder(Timestamped):
    """The work order numbers of one rule for one round (stage 4a5-1 brief 2.1). The rule's own numbers seed the
    first round; later rounds copy the previous round's."""

    round = models.ForeignKey("core.Round", on_delete=models.PROTECT, related_name="work_order_numbers")
    rule = models.ForeignKey(WorkOrderRule, on_delete=models.PROTECT, related_name="round_numbers")
    client_wo = models.CharField("client work order", max_length=100, blank=True)
    contractor_wo = models.CharField("contractor work order", max_length=100, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["round", "rule"], name="unique_round_rule_numbers")]

    def __str__(self):
        return f"Round {self.round_id} rule {self.rule_id}: {self.client_wo}"
