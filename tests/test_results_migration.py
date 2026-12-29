from sara.core.tests.helpers import contract_for  # noqa: E402
"""Stage 3b-1 3.5: results gain frequencies, technicians and tech notes; defects gain estimates; contracts default to each."""
from datetime import date

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from sara.core.models import Contract, Defect, Technician
from sara.core.tests.helpers import freq, make_asset, make_contract, rebuild_database
from sara.modules.returns.models import Return, RoundResult
from sara.modules.rounds import api as rounds_api

OLD = [("core", "0014_client_class_code"), ("returns", "0003_integrity_protect")]
NEW = [("core", "0015_result_defect_estimates"), ("returns", "0004_result_frequencies_technicians")]


def migrate(targets):
    MigrationExecutor(connection).migrate(targets)
    return MigrationExecutor(connection).loader.project_state(targets).apps


@pytest.fixture
def old_schema():
    rebuild_database()
    yield migrate(OLD)
    rebuild_database()


@pytest.mark.django_db(transaction=True)
def test_stored_frequency_moves_to_frequencies_and_back_takes_highest(old_schema):
    a = old_schema
    client = a.get_model("core", "Client").objects.create(name="C", code="RSM")
    contract = a.get_model("core", "Contract").objects.create(
        client=client, name="K", number="N-RS", start_date=date(2026, 1, 1), multi_frequency_rule="supersede")
    site = a.get_model("core", "Site").objects.create(contract=contract, name="S", code="RSMS")
    loc = a.get_model("core", "Location").objects.create(site=site, level1="B")
    group = a.get_model("core", "ClassGroup").objects.create(name="RsmGroup")
    cls = a.get_model("core", "AssetClass").objects.create(group=group, name="RsmClass")
    Asset = a.get_model("core", "Asset")
    asset = Asset.objects.create(site=site, location=loc, asset_class=cls, asset_ref="A900201")
    f6 = a.get_model("core", "Frequency").objects.create(code="RS6", months=6)
    f12 = a.get_model("core", "Frequency").objects.create(code="RS12", months=12)
    rnd = a.get_model("core", "Round").objects.create(site=site, period_label="P")
    copy = a.get_model("rounds", "WorkbookCopy").objects.create(round=rnd, copy_number=1)
    ret = a.get_model("returns", "Return").objects.create(copy=copy, file="returns/x.xlsx")
    Result = a.get_model("returns", "RoundResult")
    pk = Result.objects.create(round=rnd, asset=asset, source_return=ret, frequency=f6, result="Pass").pk

    new = migrate(NEW)
    row = new.get_model("returns", "RoundResult").objects.get(pk=pk)
    assert [f.code for f in row.frequencies.all()] == ["RS6"]
    assert row.tech_notes == "" and row.technicians.count() == 0
    assert new.get_model("core", "Contract").objects.get().multi_frequency_rule == "supersede"  # stored value kept
    row.frequencies.add(f12.pk)

    old = migrate(OLD)
    assert old.get_model("returns", "RoundResult").objects.get(pk=pk).frequency_id == f12.pk


@pytest.mark.django_db
def test_result_records_frequencies_technicians_notes_and_long_initials():
    asset = make_asset()
    from sara.core.models import Round
    rnd = Round.objects.create(site=asset.site, contract=contract_for(asset.site), period_label="R")
    ret = Return.objects.create(copy_id=rounds_api.create_copy(rnd.pk, 1), file="returns/x.xlsx")
    ab, cd = Technician.objects.create(initials="AB", name="A"), Technician.objects.create(initials="CD", name="C")
    result = RoundResult.objects.create(
        round=rnd, asset=asset, source_return=ret, result="Pass", tech_initials="AB/CD" + "x" * 35,
        tech_notes="Needs a longer bracket")
    result.frequencies.add(freq("6M"), freq("12M"))
    result.technicians.add(ab, cd)
    result.refresh_from_db()
    assert len(result.tech_initials) == 40 and result.tech_notes == "Needs a longer bracket"
    assert result.frequencies.count() == 2 and result.technicians.count() == 2
    assert not hasattr(result, "work_order_rule") and not hasattr(result, "frequency")


@pytest.mark.django_db
def test_defect_estimate_fields_default_blank():
    from sara.core.models import SeverityLevel, SeverityScale
    contract = make_contract()
    level = SeverityLevel.objects.create(scale=SeverityScale.objects.create(name="Sc", contract=contract), order=1, name="M")
    asset = make_asset()
    d = Defect.objects.create(asset=asset, location=asset.location, description="d", severity=level)
    assert (d.material_required, d.labour_required, d.plant_required) == ("", "", "")
    d.material_required, d.labour_required, d.plant_required = "1 x detector", "1 hour", "Ladder"
    d.save()
    assert Defect.objects.get(pk=d.pk).plant_required == "Ladder"


@pytest.mark.django_db
def test_new_contract_defaults_to_each():
    assert make_contract().multi_frequency_rule == Contract.MultiFrequencyRule.EACH


@pytest.mark.django_db
def test_defect_admin_shows_estimate_under_its_heading(admin_client):
    from django.urls import reverse
    html = admin_client.get(reverse("admin:core_defect_add")).content.decode()
    assert "Technician&#x27;s estimate (internal)" in html or "Technician's estimate (internal)" in html
    assert "material_required" in html


@pytest.mark.django_db(transaction=True)
def test_templates_gain_entry_columns_and_lose_them_on_reverse():
    rebuild_database()
    try:
        prev = [("rounds", "0005_templates_gain_new_fields")]
        migrate(prev)
        old = MigrationExecutor(connection).loader.project_state(prev).apps
        Contract_, Template, Field_ = (old.get_model("core", "Contract"), old.get_model("rounds", "SheetTemplate"),
                                       old.get_model("rounds", "TemplateField"))
        client = old.get_model("core", "Client").objects.create(name="C", code="TPM")
        contract = Contract_.objects.create(client=client, name="K", number="N-TPM", start_date=date(2026, 1, 1))
        tpl = Template.objects.create(contract=contract, name="T", version=1, active=True)
        keys = ["level1", "result", "defect_description", "tech_initials", "date_serviced", "zz_extra"]
        for n, k in enumerate(keys, start=1):
            Field_.objects.create(template=tpl, key=k, label="", order=n)
        new = migrate([("rounds", "0006_templates_gain_entry_columns")])
        got = list(new.get_model("rounds", "TemplateField").objects.filter(template_id=tpl.pk).order_by("order")
                   .values_list("key", flat=True))
        assert got == keys[:5] + ["tech_notes", "defect_material", "defect_labour", "defect_plant", "zz_extra"]
        back = migrate(prev)
        assert list(back.get_model("rounds", "TemplateField").objects.filter(template_id=tpl.pk).order_by("order")
                    .values_list("key", flat=True)) == keys
    finally:
        rebuild_database()
