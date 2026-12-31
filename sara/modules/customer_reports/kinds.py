"""Template kinds and their labels (stage 4a3 brief 1.1)."""
ROUND_HANDOVER = "round_handover"
ASSET_REGISTER = "asset_register"
DEFECTS = "defects"
BILLING = "billing"

KIND_CHOICES = [
    (ROUND_HANDOVER, "Round handover"),
    (ASSET_REGISTER, "Asset register"),
    (DEFECTS, "Defects"),
    (BILLING, "Billing"),
]
KIND_LABELS = dict(KIND_CHOICES)
KINDS = [k for k, _ in KIND_CHOICES]
OUTPUT_TYPES = [("text", "Text"), ("number", "Number"), ("date", "Date")]
