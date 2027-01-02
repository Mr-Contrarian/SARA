from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from sara.core.models import Timestamped

from . import combine, kinds, sources, xlsx

NOT_XLSX = "Upload the customer's template as an .xlsx file (macro workbooks are not supported)."
BOTH = "Choose a source or fixed text, not both."
FILTER_NO_VALUES = "List at least one value to leave out."
FILTER_NO_SOURCE = "Choose the column the filter reads."
FILTER_NON_ASSET = "Billing and service summary templates include every row; they take no filter."


def read_file(file) -> bytes:
    file.open("rb")
    try:
        return file.read()
    finally:
        file.close()


def check_workbook(data: bytes) -> list[str]:
    """Sheet names of an .xlsx; ValidationError(NOT_XLSX) for a macro workbook or anything else."""
    try:
        zf = xlsx.open_package(data)
        if xlsx.is_macro(zf):
            raise xlsx.NotAWorkbook("macro")
        return [name for name, _ in xlsx.sheet_parts(zf)]
    except Exception as exc:  # a bad zip, missing parts or broken XML are all "not an xlsx"
        raise ValidationError({"file": NOT_XLSX}) from exc


class CustomerTemplate(Timestamped):
    """A customer's own Excel file, kept to be filled (stage 4a3 brief 1.1)."""

    client = models.ForeignKey("core.Client", on_delete=models.PROTECT, related_name="customer_templates")
    name = models.CharField(max_length=150)
    kind = models.CharField(max_length=20, choices=kinds.KIND_CHOICES)
    file = models.FileField(upload_to="customer_templates/", max_length=300, blank=True)
    sheet_name = models.CharField(max_length=100, blank=True)
    first_data_row = models.PositiveIntegerField(default=2)
    active = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)
    # Row filter (4a5-1b brief 2): rows whose `filter_source` cell equals one of `filter_values` are left out
    filter_source = models.CharField(max_length=80, blank=True)
    filter_values = models.JSONField(default=list, blank=True)
    # Report layout (4a8 A1): a template with no workbook, shaping one of SARA's own reports. `layout_report` is the
    # report key (kinds.LAYOUT_REPORTS); blank = an uploaded customer template. The columns are the same TemplateColumn
    # rows (letter = position, `heading` = the shown label). Copies ("Save as new report") have is_default False.
    layout_report = models.CharField(max_length=20, blank=True, default="")
    is_default = models.BooleanField(default=False)
    sort = models.JSONField(default=list, blank=True)  # [{"source": key, "desc": bool}], up to kinds.MAX_SORT
    group_by = models.CharField(max_length=80, blank=True, default="")  # a column source key, or ""
    offered_filters = models.JSONField(default=list, blank=True)  # filter keys the report offers (kinds.LAYOUT_FILTERS)

    class Meta:
        ordering = ["client__code", "name"]
        constraints = [
            models.UniqueConstraint(fields=["client", "name"], name="uniq_customer_template_name"),
            models.UniqueConstraint(fields=["client", "layout_report"], condition=models.Q(is_default=True),
                                    name="uniq_default_layout"),
        ]

    def __str__(self):
        return f"{self.name} (v{self.version})"

    def clean(self):
        errors = {}
        if self.first_data_row is not None and self.first_data_row < 2:
            errors["first_data_row"] = "The first data row must be 2 or more."
        errors.update(self._layout_errors())
        if self.file:
            try:
                names = check_workbook(read_file(self.file))
            except ValidationError as exc:
                errors.update(exc.message_dict)
            else:
                if self.sheet_name and self.sheet_name not in names:
                    errors["sheet_name"] = f"The file has no sheet '{self.sheet_name}'."
        errors.update(self._filter_errors())
        if errors:
            raise ValidationError(errors)

    @property
    def is_layout(self) -> bool:
        return bool(self.layout_report)

    def _layout_errors(self) -> dict:
        """A layout has no workbook and its kind follows its report; an upload needs its workbook (4a8 A1, A2)."""
        if not self.layout_report:
            if self.is_default or self.sort or self.group_by or self.offered_filters:
                return {"layout_report": "Only a layout has a default flag, sort, group by or filters."}
            if self.kind == kinds.ASSURANCE:
                return {"kind": "Assurance is a report layout only."}
            return {} if self.file else {"file": "Upload the customer's template as an .xlsx file."}
        if self.layout_report not in kinds.LAYOUT_REPORT_LABELS:
            return {"layout_report": f"'{self.layout_report}' is not a report that takes a layout."}
        errors = {}
        if self.file:
            errors["file"] = "A layout has no workbook."
        if self.kind != kinds.LAYOUT_KIND[self.layout_report]:
            errors["kind"] = f"The {kinds.LAYOUT_REPORT_LABELS[self.layout_report]} layout is of kind {kinds.LAYOUT_KIND[self.layout_report]}."
            return errors
        sort = self.sort if isinstance(self.sort, list) else []
        if len(sort) > kinds.MAX_SORT:
            errors["sort"] = f"Sort by at most {kinds.MAX_SORT} columns."
        for item in sort:
            if not isinstance(item, dict) or not sources.is_source(self.kind, str(item.get("source", ""))):
                errors["sort"] = f"'{item.get('source', '') if isinstance(item, dict) else item}' is not a source of this report."
        if self.group_by and not sources.is_source(self.kind, self.group_by):
            errors["group_by"] = f"'{self.group_by}' is not a source of this report."
        offered = self.offered_filters if isinstance(self.offered_filters, list) else []
        allowed = {k for k, _ in kinds.LAYOUT_FILTERS.get(self.layout_report, [])}
        bad = [f for f in offered if f not in allowed and not (f.startswith("field:") and sources.is_source(self.kind, f))]
        if bad:
            errors["offered_filters"] = f"'{bad[0]}' is not a filter of this report."
        return errors

    def _filter_errors(self) -> dict:
        """Tidy `filter_values` (trimmed, empties and case-insensitive duplicates dropped, order kept) and check
        the filter (4a5-1b brief 2.2, 2.3)."""
        raw = self.filter_values if isinstance(self.filter_values, list) else []
        tidy, seen = [], set()
        for v in raw:
            text = str(v).strip()
            if text and text.lower() not in seen:
                seen.add(text.lower())
                tidy.append(text)
        self.filter_values = tidy
        self.filter_source = str(self.filter_source or "").strip()
        if self.filter_source and not tidy:
            return {"filter_values": FILTER_NO_VALUES}
        if tidy and not self.filter_source:
            return {"filter_source": FILTER_NO_SOURCE}
        if not self.filter_source:
            return {}
        if self.kind in kinds.NON_ASSET_KINDS:
            return {"filter_source": FILTER_NON_ASSET}
        if self.filter_source == "location_path" or not sources.is_source(self.kind, self.filter_source):
            return {"filter_source": f"{self.filter_source} is not a column source of this template."}
        return {}

    def save(self, *args, **kwargs):
        self.full_clean(validate_unique=False)  # the file is read and checked at every save
        if self.pk and self.file:  # a replaced file is a new version
            old = CustomerTemplate.objects.filter(pk=self.pk).values_list("file", flat=True).first()
            if old is not None and old != self.file.name:
                self.version += 1
        super().save(*args, **kwargs)


def _check_source(template, key, errors, field="source_key"):
    if key and not sources.is_source(template.kind, key):
        errors[field] = f"'{key}' is not a source of the {kinds.KIND_LABELS[template.kind]} template kind."


class JoinRules(models.Model):
    """How a list-valued source becomes cell text (4a7 brief 1.3); the code supplies the plain list. NULL join =
    the default "; " (a location path: its level separator is the column's own setting unless this is set)."""

    join_with = models.CharField(max_length=40, null=True, blank=True, default=None)
    skip_blanks = models.BooleanField(default=True)
    remove_repeats = models.BooleanField(default=True)
    # None = an ordinary column; a list = a Combined column or cell (4a7 brief 2): parts of {source|fixed, before, after, join}
    parts = models.JSONField(null=True, blank=True, default=None)

    class Meta:
        abstract = True

    def check_combined(self, errors: dict, valid_source) -> None:
        """Rules of a Combined column or cell (brief 2.2, 2.4)."""
        if self.parts is None:
            return
        if self.source_key or self.fixed_text:
            errors["source_key"] = combine.COMBINED_NOT_BOTH
        elif self.output_type != "text":
            errors["output_type"] = combine.COMBINED_TEXT_ONLY
        else:
            message = combine.check_parts(self.parts, valid_source)
            if message:
                errors["parts"] = message


class TemplateHeaderCell(JoinRules, Timestamped):
    template = models.ForeignKey(CustomerTemplate, on_delete=models.CASCADE, related_name="header_cells")
    cell = models.CharField(max_length=10)
    source_key = models.CharField(max_length=80, blank=True)
    fixed_text = models.CharField(max_length=500, blank=True)
    output_type = models.CharField(max_length=10, choices=kinds.OUTPUT_TYPES, default="text")

    class Meta:
        ordering = ["template_id", "id"]
        constraints = [models.UniqueConstraint(fields=["template", "cell"], name="uniq_template_header_cell")]

    def __str__(self):
        return f"{self.template.name} {self.cell}"

    def clean(self):
        errors = {}
        if not xlsx.valid_cell(self.cell):
            errors["cell"] = f"'{self.cell}' is not a cell reference (A1 to XFD1048576)."
        if self.source_key and self.fixed_text:
            errors["source_key"] = BOTH
        elif self.source_key and self.source_key not in sources.header_keys(self.template.kind):
            errors["source_key"] = f"'{self.source_key}' is not a source of the header cells."
        header_keys = sources.header_keys(self.template.kind)
        self.check_combined(errors, lambda key: key in header_keys)
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean(validate_unique=False)
        super().save(*args, **kwargs)


class TemplateColumn(JoinRules, Timestamped):
    template = models.ForeignKey(CustomerTemplate, on_delete=models.CASCADE, related_name="columns")
    letter = models.CharField(max_length=3)
    source_key = models.CharField(max_length=80, blank=True)
    fixed_text = models.CharField(max_length=500, blank=True)
    heading = models.CharField(max_length=100, blank=True, default="")  # a layout's shown label; blank = the source's label
    value_map = models.JSONField(default=dict, blank=True)
    output_type = models.CharField(max_length=10, choices=kinds.OUTPUT_TYPES, default="text")
    path_include_site = models.BooleanField(default=True)
    path_site_separator = models.CharField(max_length=10, default="-", blank=True)
    path_level_separator = models.CharField(max_length=10, default="/", blank=True)
    # The text put before level 2, 3 and 4; NULL = the level separator, empty = no separator (4a4 brief 6.3, 11.2).
    path_separator_2 = models.CharField(max_length=10, null=True, blank=True, default=None)
    path_separator_3 = models.CharField(max_length=10, null=True, blank=True, default=None)
    path_separator_4 = models.CharField(max_length=10, null=True, blank=True, default=None)

    class Meta:
        ordering = ["template_id", "id"]
        constraints = [models.UniqueConstraint(fields=["template", "letter"], name="uniq_template_column")]

    def __str__(self):
        return f"{self.template.name} {self.letter}"

    def clean(self):
        errors = {}
        if not xlsx.valid_column(self.letter):
            errors["letter"] = f"'{self.letter}' is not a column (A to XFD)."
        if self.source_key and self.fixed_text:
            errors["source_key"] = BOTH
        else:
            _check_source(self.template, self.source_key, errors)
        if not isinstance(self.value_map, dict):
            errors["value_map"] = "The value map must be a set of SARA value = customer word pairs."
        self.check_combined(errors, lambda key: sources.is_source(self.template.kind, key))
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean(validate_unique=False)
        super().save(*args, **kwargs)


class TemplateFill(Timestamped):
    """One fill: who, from which template version, what scope, and the fill report (brief 10.6)."""

    template = models.ForeignKey(CustomerTemplate, on_delete=models.CASCADE, related_name="fills")
    template_version = models.PositiveIntegerField()
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    scope = models.JSONField(default=dict)
    report = models.JSONField(default=dict)

    class Meta:
        ordering = ["-id"]
