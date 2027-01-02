"""Template kinds and their labels (stage 4a3 brief 1.1)."""
ROUND_HANDOVER = "round_handover"
ASSET_REGISTER = "asset_register"
DEFECTS = "defects"
QUOTE = "quote"
DEFAULT_DEFECT_STATUS = "open,quoted,approved"  # as the Defect Report: a quoted defect is still to do
BILLING = "billing"
BILLING_SUMMARY = "billing_summary"
SERVICE_SUMMARY = "service_summary"
ASSURANCE = "assurance"
ASSET_LOOKUP = "asset_lookup"  # a layout report key only; its kind is the asset register

KIND_CHOICES = [
    (ROUND_HANDOVER, "Round handover"),
    (ASSET_REGISTER, "Asset register"),
    (DEFECTS, "Defects"),
    (QUOTE, "Quote (defect rows with costs)"),
    (BILLING, "Billing"),
    (BILLING_SUMMARY, "Billing summary"),
    (SERVICE_SUMMARY, "Service summary"),
    (ASSURANCE, "Assurance (per subsystem)"),
]
BILLING_KINDS = (BILLING, BILLING_SUMMARY)  # take a round scope, need billing.view_billingline, are not asset kinds
# Service summary (4a5-1 7.14): a round scope like the handover, no billing permission, not an asset kind
ROUND_KINDS = (ROUND_HANDOVER, BILLING, BILLING_SUMMARY, SERVICE_SUMMARY)
NON_ASSET_KINDS = BILLING_KINDS + (SERVICE_SUMMARY, ASSURANCE)
KIND_LABELS = dict(KIND_CHOICES)
KINDS = [k for k, _ in KIND_CHOICES]
# Kinds a customer uploads a workbook for. The assurance kind only exists as a report layout (4a8 A1): no workbook fill.
UPLOAD_KINDS = [(k, label) for k, label in KIND_CHOICES if k != ASSURANCE]

# Report layouts (4a8 A1): a layout is a customer template with no workbook. `layout_report` names the report page or
# screen it shapes; its `kind` gives the source catalogue (the lookup card uses the asset register's).
LAYOUT_REPORTS = [
    (ASSET_REGISTER, "Asset Register"), (DEFECTS, "Defect Report"), (SERVICE_SUMMARY, "Service summary"),
    (ASSURANCE, "Assurance Report"), (ASSET_LOOKUP, "Asset lookup card"),
]
LAYOUT_REPORT_LABELS = dict(LAYOUT_REPORTS)
LAYOUT_KIND = {ASSET_REGISTER: ASSET_REGISTER, DEFECTS: DEFECTS, SERVICE_SUMMARY: SERVICE_SUMMARY,
               ASSURANCE: ASSURANCE, ASSET_LOOKUP: ASSET_REGISTER}
# Filters a layout may offer per report (4a8 A2); `field:<key>` (a field with a value list) is added for the asset kinds.
LAYOUT_FILTERS = {
    ASSET_REGISTER: [("site", "Site"), ("levels", "Each location level"), ("group", "Class group"), ("class", "Class"),
                     ("status", "Status"), ("barcode", "Barcode present"), ("make", "Make"), ("model", "Model"),
                     ("q", "Find")],
    DEFECTS: [("site", "Site"), ("contract", "Contract"), ("group", "Class group"), ("building", "Building"),
              ("status", "Status"), ("priority", "Priority")],
    SERVICE_SUMMARY: [("client", "Client"), ("contract", "Contract"), ("sites", "Sites"), ("date_from", "Date from"),
                      ("date_to", "Date to")],
    ASSURANCE: [("round", "Round"), ("group_by", "Group by")],
    ASSET_LOOKUP: [("site", "Site"), ("levels", "Each location level"), ("class", "Class")],
}
MAX_SORT = 3
OUTPUT_TYPES = [("text", "Text"), ("number", "Number"), ("date", "Date")]
