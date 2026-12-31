from django.db import models


class BillingLine(models.Model):
    """One frozen line of billing, written at approval (stage 4 brief 4.1, data-model 4.2).

    The texts and prices are copies, so a later price or name change never rewrites what was billed. A
    database trigger refuses any UPDATE except `exported_at` and `rate_line` becoming NULL.
    """

    class Kind(models.TextChoices):
        ASSET = "asset", "Asset"
        LUMP_SUM = "lump_sum", "Lump sum"

    kind = models.CharField(max_length=20, choices=Kind.choices)
    round = models.ForeignKey("core.Round", on_delete=models.PROTECT, related_name="billing_lines")
    result = models.ForeignKey(
        "returns.RoundResult", null=True, blank=True, on_delete=models.PROTECT, related_name="billing_lines",
        help_text="Blank for a lump sum.")
    frequency = models.ForeignKey("core.Frequency", on_delete=models.PROTECT, related_name="+")
    work_order_rule = models.ForeignKey(
        "work_order_rules.WorkOrderRule", on_delete=models.PROTECT, related_name="billing_lines")
    rate_line = models.ForeignKey(
        "pricing.RateLine", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        help_text="Blank for a lump sum.")
    contract_number = models.CharField(max_length=60, blank=True)
    client_wo = models.CharField(max_length=100, blank=True)
    contractor_wo = models.CharField(max_length=100, blank=True)
    asset_ref = models.CharField(max_length=60, blank=True)
    class_name = models.CharField(max_length=150, blank=True)
    subsystem_name = models.CharField(max_length=150, blank=True)
    sor_code = models.CharField(max_length=50, blank=True)
    rate_description = models.CharField(max_length=300, blank=True)
    client_group_code = models.CharField(max_length=60, blank=True)
    client_class_code = models.CharField(max_length=60, blank=True)
    client_asset_id = models.CharField(max_length=200, blank=True)
    frequency_code = models.CharField(max_length=20)
    rate_variant = models.CharField(max_length=100, blank=True)
    qty = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    exported_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["round_id", "client_wo", "asset_ref", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["result", "frequency"], condition=models.Q(kind="asset"), name="uniq_billing_asset_line"),
            models.UniqueConstraint(
                fields=["round", "work_order_rule"], condition=models.Q(kind="lump_sum"),
                name="uniq_billing_lump_sum"),
            models.CheckConstraint(
                condition=(models.Q(kind="asset", result__isnull=False)
                           | models.Q(kind="lump_sum", result__isnull=True)),
                name="billing_kind_matches_result"),
        ]

    def __str__(self):
        return f"{self.client_wo} {self.asset_ref or 'lump sum'} {self.frequency_code} {self.total}"
