"""Template kinds and their labels (stage 4a3 brief 1.1)."""
ROUND_HANDOVER = "round_handover"
ASSET_REGISTER = "asset_register"
DEFECTS = "defects"
BILLING = "billing"
BILLING_SUMMARY = "billing_summary"

KIND_CHOICES = [
    (ROUND_HANDOVER, "Round handover"),
    (ASSET_REGISTER, "Asset register"),
    (DEFECTS, "Defects"),
    (BILLING, "Billing"),
    (BILLING_SUMMARY, "Billing summary"),
]
BILLING_KINDS = (BILLING, BILLING_SUMMARY)  # take a round scope, need billing.view_billingline, are not asset kinds
ROUND_KINDS = (ROUND_HANDOVER, BILLING, BILLING_SUMMARY)
KIND_LABELS = dict(KIND_CHOICES)
KINDS = [k for k, _ in KIND_CHOICES]
OUTPUT_TYPES = [("text", "Text"), ("number", "Number"), ("date", "Date")]
