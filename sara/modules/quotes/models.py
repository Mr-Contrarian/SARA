from django.db import models

from sara.core.models import Timestamped


class Quote(Timestamped):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ISSUED = "issued", "Issued"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        EXPIRED = "expired", "Expired"

    contract = models.ForeignKey("core.Contract", on_delete=models.PROTECT, related_name="quotes")
    site = models.ForeignKey("core.Site", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=40)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    client_ref = models.CharField(max_length=100, blank=True)
    issued_on = models.DateField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["contract_id", "number"]
        constraints = [models.UniqueConstraint(fields=["contract", "number"], name="uniq_quote_number")]

    def __str__(self):
        return f"Quote {self.number}"


class QuoteLine(Timestamped):
    class Kind(models.TextChoices):
        REMEDIAL = "remedial", "Remedial"
        LABOUR = "labour", "Labour"
        PART = "part", "Part"
        HIRE = "hire", "Hire (equipment or plant)"

    quote = models.ForeignKey(Quote, on_delete=models.CASCADE, related_name="lines")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    defect = models.ForeignKey("core.Defect", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    rate_line = models.ForeignKey(
        "pricing.RateLine", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    labour_role = models.ForeignKey(
        "pricing.LabourRole", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    work_type = models.ForeignKey(
        "pricing.WorkType", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    hours = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    qty = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    description = models.CharField(max_length=300, blank=True)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    # Stage 4c: the price as worked out when the line was saved (a later rate change never alters a saved quote).
    cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)  # part: cost before markup
    markup_pct = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)  # part: markup applied
    billed_hours = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)  # labour: max(hours, minimum)
    rate_rule = models.CharField(max_length=200, blank=True)  # labour: the 8b rule that gave the hourly rate
    line_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    class Meta:
        ordering = ["quote_id", "id"]

    def __str__(self):
        return f"{self.kind}: {self.description}"


class QuoteDefect(Timestamped):
    """A defect on a quote (with or without lines)."""

    quote = models.ForeignKey(Quote, on_delete=models.CASCADE, related_name="quote_defects")
    defect = models.ForeignKey("core.Defect", on_delete=models.PROTECT, related_name="+")
    when_completed = models.CharField(max_length=200, blank=True)  # "when can work be completed"

    class Meta:
        ordering = ["quote_id", "id"]
        constraints = [models.UniqueConstraint(fields=["quote", "defect"], name="uniq_quote_defect")]

    def __str__(self):
        return f"{self.quote} / defect {self.defect_id}"


class QuoteCounter(Timestamped):
    """The last quote number issued; one row (pk 1). Numbers are never reused, even when a draft goes."""

    last = models.PositiveIntegerField(default=0)

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)
