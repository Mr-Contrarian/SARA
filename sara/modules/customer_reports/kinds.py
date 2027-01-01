"""Template kinds and their labels (stage 4a3 brief 1.1)."""
ROUND_HANDOVER = "round_handover"
ASSET_REGISTER = "asset_register"
DEFECTS = "defects"
QUOTE = "quote"
DEFAULT_DEFECT_STATUS = "open,quoted,approved"  # as the Defect Report: a quoted defect is still to do
BILLING = "billing"
BILLING_SUMMARY = "billing_summary"
SERVICE_SUMMARY = "service_summary"

KIND_CHOICES = [
    (ROUND_HANDOVER, "Round handover"),
    (ASSET_REGISTER, "Asset register"),
    (DEFECTS, "Defects"),
    (QUOTE, "Quote (defect rows with costs)"),
    (BILLING, "Billing"),
    (BILLING_SUMMARY, "Billing summary"),
    (SERVICE_SUMMARY, "Service summary"),
]
BILLING_KINDS = (BILLING, BILLING_SUMMARY)  # take a round scope, need billing.view_billingline, are not asset kinds
# Service summary (4a5-1 7.14): a round scope like the handover, no billing permission, not an asset kind
ROUND_KINDS = (ROUND_HANDOVER, BILLING, BILLING_SUMMARY, SERVICE_SUMMARY)
NON_ASSET_KINDS = BILLING_KINDS + (SERVICE_SUMMARY,)
KIND_LABELS = dict(KIND_CHOICES)
KINDS = [k for k, _ in KIND_CHOICES]
OUTPUT_TYPES = [("text", "Text"), ("number", "Number"), ("date", "Date")]
