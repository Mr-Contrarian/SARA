"""Admin-section screens on the shell (stage 4b-2 section 3): Users and the Audit log. Admin only (spec 2)."""
from datetime import datetime, time, timedelta

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.models import Group
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from . import filterbar, lists, screens
from .models import AuditEntry
from .roles import ROLE_GROUPS, require_perm
from .screens import Column, ListScreen

User = get_user_model()
HELP = "user-accounts.using-the-users-screen"
HELP_AUDIT = "user-accounts.using-the-audit-log"
AUDIT_LIMIT = 500


def _role(user):
    names = [g.name for g in user.groups.all() if g.name in ROLE_GROUPS]
    return ", ".join(names) or ("Superuser" if user.is_superuser else "None")


class UserForm(forms.ModelForm):
    role = forms.ChoiceField(choices=[(r, r) for r in ROLE_GROUPS], label="Role group")

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email", "role", "is_active")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["is_active"].label = "Active"
        self.fields["is_active"].initial = True
        if self.instance.pk:
            current = [g.name for g in self.instance.groups.all() if g.name in ROLE_GROUPS]
            self.fields["role"].initial = current[0] if current else ""
            self.extra_html = format_html('<p><a href="{}">Set password</a></p>',
                                          reverse("user_password", args=[self.instance.pk]))
        else:
            self.extra_html = format_html("<p>Set the password after saving: a new account cannot sign in until you do.</p>")

    def _save_m2m(self):  # ModelForm.save(commit=False) hands this out as save_m2m
        super()._save_m2m()
        keep = [g for g in self.instance.groups.all() if g.name not in ROLE_GROUPS]
        self.instance.groups.set(keep + [Group.objects.get(name=self.cleaned_data["role"])])

    def save(self, commit=True):
        if not self.instance.pk:
            self.instance.set_unusable_password()
        return super().save(commit=commit)


def _record(entry):
    return f"{entry.model.rpartition('.')[2]} #{entry.object_id}"


USERS = ListScreen(
    key="core.users", title="Users", help_key=HELP,
    columns=[Column("username", "Username"), Column("name", "Name"), Column("email", "Email"),
             Column("role", "Role"), Column("is_active", "Active"), Column("last_login", "Last login")],
    default_columns=["username", "name", "email", "role", "is_active", "last_login"],
    model="auth.User", panel_form="sara.core.account_views.UserForm", retire_field="is_active",
    display={
        "name": lambda o: o.get_full_name(),
        "role": _role,
        "last_login": lambda o: f"{timezone.localtime(o.last_login):%Y-%m-%d %H:%M}" if o.last_login else "Never",
    },
)

AUDIT = ListScreen(
    key="core.audit_log", title="Audit log", help_key=HELP_AUDIT,
    columns=[Column("at", "When"), Column("user", "User"), Column("action", "Action"), Column("record", "Record")],
    default_columns=["at", "user", "action", "record"], model="core.AuditEntry",
    row_url=lambda o: reverse("audit_entry", args=[o.pk]),
    display={"at": lambda o: f"{timezone.localtime(o.at):%Y-%m-%d %H:%M:%S}", "user": lambda o: str(o.user or ""),
             "record": lambda o: _record(o)},
)

for _screen in (USERS, AUDIT):
    try:
        screens.get(_screen.key)
    except KeyError:
        screens.register(_screen)


@require_perm("auth.view_user")
def users(request):
    bar = filterbar.Bar(request, text_label="Search users")
    qs = User.objects.prefetch_related("groups").order_by("username")
    if bar.text:
        qs = qs.filter(Q(username__icontains=bar.text) | Q(first_name__icontains=bar.text)
                       | Q(last_name__icontains=bar.text) | Q(email__icontains=bar.text))
    return lists.serve(request, USERS, qs, filters_html=bar.html(), empty="No users match.")


@require_perm("auth.change_user")
def user_password(request, pk):
    target = get_object_or_404(User, pk=pk)
    form = SetPasswordForm(target, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Password set for {target.username}.")
        return redirect("users")
    return render(request, "sara/user_password.html", {
        "form": form, "target": target, "title": f"Set password for {target.username}",
        "crumbs": [("Users", reverse("users"))], "crumb_here": f"Set password for {target.username}",
    })


def _day(value, end=False):
    try:
        d = datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None
    start = timezone.make_aware(datetime.combine(d, time.min))
    return start + timedelta(days=1) if end else start


@require_perm("core.view_auditentry")
def audit_log(request):
    users_ = AuditEntry.objects.exclude(user__isnull=True).values_list("user_id", "user__username").distinct()
    models_ = AuditEntry.objects.values_list("model", flat=True).distinct().order_by("model")
    bar = filterbar.Bar(
        request,
        [filterbar.Select("user", "User", sorted(users_, key=lambda r: r[1])),
         filterbar.Select("model", "Record type", [(m, m.rpartition(".")[2]) for m in models_])],
        text_label="Search record id", dates=[filterbar.Date("from", "From"), filterbar.Date("to", "To")])
    qs = AuditEntry.objects.select_related("user")
    if bar.int("user"):
        qs = qs.filter(user_id=bar.int("user"))
    if bar["model"]:
        qs = qs.filter(model=bar["model"])
    if bar["from"] and _day(bar["from"]):
        qs = qs.filter(at__gte=_day(bar["from"]))
    if bar["to"] and _day(bar["to"]):
        qs = qs.filter(at__lt=_day(bar["to"], end=True))
    if bar.text:
        qs = qs.filter(Q(object_id__icontains=bar.text) | Q(model__icontains=bar.text))
    total = qs.count()
    empty = "No audit entries match."
    if total > AUDIT_LIMIT:
        empty = f"Showing the newest {AUDIT_LIMIT} of {total}; narrow the filters to see the rest."
    return lists.serve(request, AUDIT, qs[:AUDIT_LIMIT], filters_html=bar.html(), empty=empty)


@require_perm("core.view_auditentry")
def audit_entry(request, pk):
    entry = get_object_or_404(AuditEntry.objects.select_related("user"), pk=pk)
    before, after = entry.before or {}, entry.after or {}
    changes = []
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(set(before) | set(after)):
            if key not in before or key not in after or before[key] != after[key]:
                changes.append({"field": key, "before": before.get(key, ""), "after": after.get(key, "")})
    return render(request, "sara/audit_entry.html", {
        "entry": entry, "changes": changes, "record": _record(entry), "title": f"Audit entry {entry.pk}",
        "crumbs": [("Audit log", reverse("audit_log"))], "crumb_here": f"Entry {entry.pk}",
    })
