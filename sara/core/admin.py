from django import forms
from django.contrib import admin, messages
from django.contrib.admin.utils import unquote
from django.db.models import Case, CharField, F, ProtectedError, Value, When
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.db.models import Q

from . import containers, models
from .fields import field_for_role, fields_for_class

REFUSED_DELETE = "This record has service evidence or dependent records. Make it inactive instead."


class ProtectedDeleteMixin:
    """A delete that service evidence or other records depend on is refused with one plain message
    (spec 5, integrity rule 1); a record with nothing depending on it can still be deleted."""

    def delete_view(self, request, object_id, extra_context=None):
        obj = self.get_object(request, unquote(object_id))
        if obj is not None and request.method == "POST":
            *_, protected = self.get_deleted_objects([obj], request)
            if protected:
                self.message_user(request, REFUSED_DELETE, messages.ERROR)
                opts = self.model._meta
                return HttpResponseRedirect(reverse(f"admin:{opts.app_label}_{opts.model_name}_change", args=[obj.pk]))
        return super().delete_view(request, object_id, extra_context)

    def delete_queryset(self, request, queryset):
        try:
            super().delete_queryset(request, queryset)
        except ProtectedError:
            self.message_user(request, REFUSED_DELETE, messages.ERROR)


class MakeInactiveMixin(ProtectedDeleteMixin):
    """Clients and contracts are made inactive, never bulk-deleted."""

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions


class ReadOnlyAdmin(admin.ModelAdmin):
    """Records nobody edits by hand: the audit log and the help topics (rebuilt by sync_help)."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(models.AuditEntry)
class AuditEntryAdmin(ReadOnlyAdmin):
    list_display = ("at", "user", "action", "model", "object_id")
    list_filter = ("action", "model")
    search_fields = ("model", "object_id")


@admin.register(models.HelpTopic)
class HelpTopicAdmin(ReadOnlyAdmin):
    list_display = ("key", "page", "anchor", "title")
    search_fields = ("key", "title")


class AssetForm(forms.ModelForm):
    """One `value__<key>` form field per field that applies to the asset's class (spec 5a.3)."""

    class Meta:
        model = models.Asset
        exclude = ("values",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._value_fields = {}
        asset_class = self._current_class()
        if asset_class is None:
            return
        stored = (self.instance.values or {}) if self.instance.pk else {}
        for field in fields_for_class(asset_class):
            name = f"value__{field.key}"
            self.fields[name] = self._build(field)
            self.fields[name].initial = stored.get(field.key)
            self._value_fields[name] = field

    def _current_class(self):
        if self.instance.pk and self.instance.asset_class_id:
            return self.instance.asset_class
        raw = self.data.get("asset_class") if self.is_bound else self.initial.get("asset_class")
        return models.AssetClass.objects.filter(pk=raw).first() if raw else None

    @staticmethod
    def _build(field):
        if field.type == models.Field.Type.YESNO:
            return forms.BooleanField(required=False, label=field.label, help_text=field.help_text)
        if field.type == models.Field.Type.LIST:
            if field.role == models.Field.Role.MANUFACTURER:
                items = list(models.Manufacturer.objects.order_by("name").values_list("name", flat=True))
            else:
                items = field.value_list.current_items()
            return forms.ChoiceField(
                required=False, label=field.label, help_text=field.help_text,
                choices=[("", "---------")] + [(i, i) for i in items],
            )
        return forms.CharField(required=False, label=field.label, help_text=field.help_text, widget=forms.TextInput)

    def _post_clean(self):
        values = dict(self.instance.values or {})
        for name, field in self._value_fields.items():
            if name not in self.cleaned_data:
                continue
            value = self.cleaned_data[name]
            if field.type == models.Field.Type.YESNO and value is False:
                value = None  # an unticked box means unset
            values[field.key] = value
        self.instance.values = values
        super()._post_clean()  # runs Asset.clean(), which validates and normalises `values`


@admin.action(description="Accept suggested parent")
def accept_suggested_parent(modeladmin, request, queryset):
    count = containers.accept_suggestions(list(queryset.values_list("pk", flat=True)))
    modeladmin.message_user(request, f"Parent set on {count} asset(s).", messages.SUCCESS)


SITE_PARAM = "site__id__exact"


def _chosen_site(request):
    raw = request.GET.get(SITE_PARAM, "")
    return models.Site.objects.filter(pk=raw).first() if raw.isdigit() else None


class LocationLevelFilter(admin.SimpleListFilter):
    """One filter per location level (stage 3b-3 section 6).

    Shown only when one site is chosen and the site uses the level; lists the distinct values among
    the assets already narrowed by the site and the higher levels; choosing a level clears the lower ones.
    """

    level = 1

    def __init__(self, request, params, model, model_admin):
        self.site = _chosen_site(request)
        self.higher = {n: request.GET.get(f"level{n}", "") for n in range(1, self.level)}
        super().__init__(request, params, model, model_admin)

    @property
    def title(self):
        names = self.site.level_names() if self.site else []
        return names[self.level - 1] if len(names) >= self.level and names[self.level - 1] else f"Level {self.level}"

    def _narrowed(self):
        qs = models.Asset.objects.filter(site=self.site)
        for n, value in self.higher.items():
            if value:
                qs = qs.filter(**{f"location__level{n}": value})
        return qs

    def has_output(self):
        if self.site is None:
            return False
        names = self.site.level_names()
        return len(names) >= self.level and bool((names[self.level - 1] or "").strip())

    def lookups(self, request, model_admin):
        if not self.has_output():
            return []
        field = f"location__level{self.level}"
        values = self._narrowed().exclude(**{field: ""}).values_list(field, flat=True).distinct().order_by(field)
        return [(v, v) for v in values]

    def queryset(self, request, queryset):
        value = self.value()
        if self.site is None or not value:
            return queryset  # level parameters are ignored when no site is chosen
        return queryset.filter(**{f"location__level{self.level}": value})

    def choices(self, changelist):
        lower = [f"level{n}" for n in range(self.level + 1, 5)]
        yield {"selected": self.value() is None, "query_string": changelist.get_query_string(remove=[self.parameter_name] + lower),
               "display": "All"}
        for lookup, title in self.lookup_choices:
            yield {"selected": self.value() == str(lookup),
                   "query_string": changelist.get_query_string({self.parameter_name: lookup}, lower),
                   "display": title}


def _level_filter(n):
    return type(f"Level{n}Filter", (LocationLevelFilter,), {"level": n, "parameter_name": f"level{n}"})


@admin.register(models.Asset)
class AssetAdmin(ProtectedDeleteMixin, admin.ModelAdmin):
    form = AssetForm
    list_display = ("asset_ref", "description", "site", "location_path", "asset_class", "status")
    list_filter = ("status", "site", _level_filter(1), _level_filter(2), _level_filter(3), _level_filter(4),
                   "asset_class__group")

    @admin.display(description="Location", ordering="location__level1")
    def location_path(self, obj):
        return " / ".join(obj.location.path()) if obj.location_id else ""
    readonly_fields = ("asset_ref", "suggested_parents")
    actions = [accept_suggested_parent]

    def _class_for(self, request, obj):
        if obj is not None and obj.pk:
            return obj.asset_class
        raw = request.POST.get("asset_class") or request.GET.get("asset_class")
        return models.AssetClass.objects.filter(pk=raw).first() if raw and str(raw).isdigit() else None

    def get_fieldsets(self, request, obj=None):
        fieldsets = list(super().get_fieldsets(request, obj))
        asset_class = self._class_for(request, obj)
        if asset_class is not None:
            names = [f"value__{f.key}" for f in fields_for_class(asset_class)]
            if names:
                fieldsets.append(("Values", {"fields": names}))
        return fieldsets

    def get_form(self, request, obj=None, change=False, **kwargs):
        # The value__ fields are added per instance by AssetForm; the factory must not look for them.
        fields = kwargs.get("fields")
        if fields:
            kwargs["fields"] = [f for f in fields if not str(f).startswith("value__")]
        return super().get_form(request, obj, change=change, **kwargs)

    @admin.display(description="Description")
    def description(self, obj):
        return obj.value("description")

    @admin.display(description="Suggested parents")
    def suggested_parents(self, obj):
        if obj is None or not obj.pk:
            return "-"
        barcode = field_for_role("barcode")
        parts = [
            f"{(c.values or {}).get(barcode.key, '') if barcode else ''} {c.asset_ref}".strip()
            for c in containers.suggest_parents(obj)
        ]
        return ", ".join(parts) or "None"

    def get_search_results(self, request, queryset, search_term):
        term = (search_term or "").strip()
        if not term:
            return queryset, False
        client_ids = set(queryset.values_list("site__client_id", flat=True))
        hits = [a.pk for cid in client_ids for a in containers.find_by_barcode(cid, term)]
        if hits:  # an exact barcode match: the container and its contents
            return queryset.filter(pk__in=hits), False
        query = Q(asset_ref__icontains=term)
        for n in range(1, 5):
            query |= Q(**{f"location__level{n}__icontains": term})
        description = field_for_role("description")
        if description:
            query |= Q(**{f"values__{description.key}__icontains": term})
        barcode = field_for_role("barcode")
        if barcode:  # only classes that have a barcode field hold the key, so others never match
            query |= Q(**{f"values__{barcode.key}__icontains": term})
        return queryset.filter(query), False


@admin.register(models.Contract)
class ContractAdmin(MakeInactiveMixin, admin.ModelAdmin):
    list_display = ("number", "name", "client", "status", "start_date", "end_date")
    list_filter = ("status", "client")
    actions = ["make_inactive"]

    @admin.action(description="Make inactive")
    def make_inactive(self, request, queryset):
        count = 0
        for contract in queryset:
            contract.status = models.Contract.Status.CLOSED
            contract.save()
            count += 1
        self.message_user(request, f"{count} contract(s) made inactive.")


def _roots():
    """{top-level group name: [ids of it and every group below it]}, one query."""
    parent = dict(models.ClassGroup.objects.values_list("pk", "parent_id"))
    names = dict(models.ClassGroup.objects.values_list("pk", "name"))
    out = {}
    for pk in parent:
        top, seen = pk, {pk}
        while parent[top] is not None and parent[top] not in seen:
            top = parent[top]
            seen.add(top)
        out.setdefault(names[top], []).append(pk)
    return out


def subsystem_case(*paths):
    """The top-level group name of a group id at any of these paths (e.g. `group_id`), for ordering and filtering."""
    whens = []
    for name, ids in _roots().items():
        cond = Q()
        for path in paths:
            cond |= Q(**{f"{path}__in": ids})
        whens.append(When(cond, then=Value(name)))
    return Case(*whens, default=Value(""), output_field=CharField())


class SubsystemFilter(admin.SimpleListFilter):
    title = "subsystem"
    parameter_name = "subsystem"
    paths = ("class_group_id", "asset_class__group_id")

    def lookups(self, request, model_admin):
        return [(name, name) for name in sorted(_roots())]

    def queryset(self, request, queryset):
        if not self.value():
            return queryset
        ids = _roots().get(self.value(), [])
        cond = Q()
        for path in self.paths:
            cond |= Q(**{f"{path}__in": ids})
        return queryset.filter(cond)


@admin.register(models.ClientClassCode)
class ClientClassCodeAdmin(admin.ModelAdmin):
    list_display = ("client", "subsystem_name", "class_name", "code", "barcode_required",
                    "make_required", "model_required", "serial_required", "is_group")
    list_filter = ("client", "barcode_required", "make_required", "model_required", "serial_required", "is_group",
                   SubsystemFilter)
    search_fields = ("code", "asset_class__name", "class_group__name")

    def get_queryset(self, request):
        return (super().get_queryset(request).select_related("client", "class_group", "asset_class")
                .annotate(_subsystem=subsystem_case("class_group_id", "asset_class__group_id")))

    def get_ordering(self, request):
        # The change list ignores a queryset's own order_by, so the default order lives here.
        return ["client__code", subsystem_case("class_group_id", "asset_class__group_id").asc(),
                F("asset_class__name").asc(nulls_first=True), "class_group__name", "code"]

    @admin.display(description="Subsystem")
    def subsystem_name(self, obj):
        return obj._subsystem

    @admin.display(description="Class", ordering="asset_class__name")
    def class_name(self, obj):
        return obj.asset_class.name if obj.asset_class_id else ""

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "asset_class":
            kwargs["queryset"] = models.AssetClass.objects.select_related("group").annotate(
                _subsystem=subsystem_case("group_id")).order_by("_subsystem", "name")
        elif db_field.name == "class_group":
            kwargs["queryset"] = models.ClassGroup.objects.annotate(
                _subsystem=subsystem_case("id")).order_by("_subsystem", "name")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(models.Client)
class ClientAdmin(MakeInactiveMixin, admin.ModelAdmin):
    list_display = ("code", "name", "active")
    list_filter = ("active",)
    actions = ["make_inactive"]

    @admin.action(description="Make inactive")
    def make_inactive(self, request, queryset):
        count = 0
        for client in queryset:
            client.active = False
            client.save()
            count += 1
        self.message_user(request, f"{count} client(s) made inactive.")


class SeverityLevelInline(admin.TabularInline):
    model = models.SeverityLevel
    extra = 0
    max_num = 5
    fields = ("rank", "name", "description", "target_response_hours", "colour")


@admin.register(models.SeverityScale)
class SeverityScaleAdmin(admin.ModelAdmin):
    list_display = ("name", "contract", "is_preset", "source_preset")
    inlines = [SeverityLevelInline]


@admin.register(models.Site)
class SiteAdmin(ProtectedDeleteMixin, admin.ModelAdmin):
    list_display = ("code", "name", "client")
    fieldsets = (
        (None, {"fields": ("client", "name", "code", "address", "access_notes")}),
        ("Site asset refs", {"fields": ("ref_prefix", "next_ref_number")}),
        ("Location level names", {"fields": ("level1_name", "level2_name", "level3_name", "level4_name")}),
    )


@admin.register(models.Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ("site", "level1", "level2", "level3", "level4")
    list_filter = ("site",)


class TopLevelFilter(admin.SimpleListFilter):
    title = "level"
    parameter_name = "top"

    def lookups(self, request, model_admin):
        return [("1", "Top level (subsystems)")]

    def queryset(self, request, queryset):
        return queryset.filter(parent__isnull=True) if self.value() == "1" else queryset


@admin.register(models.ClassGroup)
class ClassGroupAdmin(admin.ModelAdmin):
    list_display = ("path_display", "parent", "order")
    list_filter = (TopLevelFilter,)

    @admin.display(description="Path")
    def path_display(self, obj):
        return obj.path()


class AssetClassAliasInline(admin.TabularInline):
    model = models.AssetClassAlias
    extra = 0


class ManufacturerAliasInline(admin.TabularInline):
    model = models.ManufacturerAlias
    extra = 0


@admin.register(models.AssetClass)
class AssetClassAdmin(admin.ModelAdmin):
    inlines = [AssetClassAliasInline]
    list_display = ("name", "subsystem_name", "group", "container", "requires_barcode", "billable",
                    "rate_variant_required")
    list_filter = ("group",)
    search_fields = ("name",)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("group").annotate(_subsystem=subsystem_case("group_id"))

    def get_ordering(self, request):
        return [subsystem_case("group_id").asc(), "name"]

    @admin.display(description="Subsystem")
    def subsystem_name(self, obj):
        return obj._subsystem


class ValueListItemInline(admin.TabularInline):
    model = models.ValueListItem
    extra = 0
    can_delete = False  # items are retired (retired_at), never deleted


@admin.register(models.ValueListGroup)
class ValueListGroupAdmin(admin.ModelAdmin):
    list_display = ("name", "order")


@admin.register(models.ValueList)
class ValueListAdmin(admin.ModelAdmin):
    list_display = ("name", "key", "group", "active")
    inlines = [ValueListItemInline]


class FieldAdminForm(forms.ModelForm):
    class Meta:
        model = models.Field
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The brief wants no pre-selected choice on a new field.
        self.fields["audience"].error_messages["required"] = "Choose who sees this field: customer or internal."

    def clean(self):
        data = super().clean()
        if data.get("role") == models.Field.Role.SITE_REF and (
                data.get("applies_to_groups") or data.get("applies_to_classes")):
            raise forms.ValidationError(models.SITE_REF_TEXT)
        return data


@admin.register(models.Field)
class FieldAdmin(admin.ModelAdmin):
    form = FieldAdminForm
    list_display = ("label", "key", "type", "role", "audience", "unique", "active", "order")
    list_filter = ("type", "audience", "active")
    filter_horizontal = ("applies_to_groups", "applies_to_classes")


@admin.register(models.Round)
class RoundAdmin(ProtectedDeleteMixin, admin.ModelAdmin):
    list_display = ("site", "contract", "period_label", "status", "planned_start", "planned_end")
    list_filter = ("status", "site", "contract")

    def has_add_permission(self, request):
        # A round is planned on the Plan a round screen: an admin-added round skipped planning and got no
        # work order numbers (stage 4a5-1b brief section 1.5).
        return False


@admin.register(models.Defect)
class DefectAdmin(admin.ModelAdmin):
    list_display = ("id", "description", "severity", "category", "status", "needs_inspection")
    list_filter = ("status", "needs_inspection")
    fieldsets = (
        (None, {"fields": ("asset", "location", "round", "description", "severity", "category", "status", "needs_inspection")}),
        ("Technician's estimate (internal)", {"fields": ("material_required", "labour_required", "plant_required")}),
    )


admin.site.register(models.Frequency)


@admin.register(models.Manufacturer)
class ManufacturerAdmin(admin.ModelAdmin):
    inlines = [ManufacturerAliasInline]


admin.site.register(models.Technician)
admin.site.register(models.SeverityLevel)
admin.site.register(models.UserProfile)
