from sara.core.tests.helpers import contract_for  # noqa: E402
import pytest
from django.db import IntegrityError, transaction

from sara.core.tests.helpers import make_asset, make_contract
from sara.modules.rounds import api
from sara.modules.rounds.models import CopyAsset, SheetTemplate, TemplateField, WorkbookCopy

pytestmark = pytest.mark.django_db


def test_column_keys_are_core_then_active_fields():
    from sara.core.models import Field

    from sara.modules.rounds.models import CORE_KEYS

    assert len(CORE_KEYS) == 18
    before = api.column_keys()
    assert before[:18] == CORE_KEYS
    Field.objects.create(key="zz_colour", label="Colour", type=Field.Type.TEXT, order=999, audience="customer")
    Field.objects.create(key="zz_old", label="Old", type=Field.Type.TEXT, active=False, audience="customer")
    after = api.column_keys()
    assert after[:18] == CORE_KEYS and after[18:] == before[18:] + ["zz_colour"]


def test_one_active_template_per_contract():
    contract = make_contract()
    SheetTemplate.objects.create(contract=contract, name="a", active=True)
    SheetTemplate.objects.create(contract=contract, name="b", active=False)
    with pytest.raises(IntegrityError), transaction.atomic():
        SheetTemplate.objects.create(contract=contract, name="c", active=True)


def test_field_key_unique_per_template():
    tpl = SheetTemplate.objects.create(contract=make_contract(), name="a")
    TemplateField.objects.create(template=tpl, key="result", label="Result")
    with pytest.raises(IntegrityError), transaction.atomic():
        TemplateField.objects.create(template=tpl, key="result", label="Again")


def test_copy_numbers_and_assets_unique():
    from sara.core.models import Round

    asset = make_asset()
    rnd = Round.objects.create(site=asset.site, contract=contract_for(asset.site), period_label="R1")
    copy = WorkbookCopy.objects.create(round=rnd, copy_number=1)
    CopyAsset.objects.create(copy=copy, asset=asset)
    with pytest.raises(IntegrityError), transaction.atomic():
        CopyAsset.objects.create(copy=copy, asset=asset)
    with pytest.raises(IntegrityError), transaction.atomic():
        WorkbookCopy.objects.create(round=rnd, copy_number=1)


def test_create_copy_api_returns_id_and_rejects_duplicate_number():
    from django.core.exceptions import ValidationError

    from sara.core.models import Round

    asset = make_asset()
    rnd = Round.objects.create(site=asset.site, contract=contract_for(asset.site), period_label="R2")
    copy_id = api.create_copy(rnd.pk, 1)
    copy = WorkbookCopy.objects.get(pk=copy_id)
    assert (copy.round_id, copy.copy_number, copy.status, copy.version) == (rnd.pk, 1, "issued", 1)
    with pytest.raises(ValidationError):
        api.create_copy(rnd.pk, 1)


# ---- stage 2: hidden-key rule and copy file fields -------------------------------------------

LOCKED = ["level1", "subsystem", "asset_class", "result"]


@pytest.mark.parametrize("key", LOCKED)
def test_locked_keys_cannot_be_hidden_full_clean(key):
    from django.core.exceptions import ValidationError

    tpl = SheetTemplate.objects.create(contract=make_contract(), name="t")
    field = TemplateField(template=tpl, key=key, label=key, hidden=True)
    with pytest.raises(ValidationError, match="cannot be hidden"):
        field.full_clean()


@pytest.mark.parametrize("key", LOCKED)
def test_locked_keys_cannot_be_hidden_on_plain_save(key):
    from django.core.exceptions import ValidationError

    tpl = SheetTemplate.objects.create(contract=make_contract(), name="t")
    with pytest.raises(ValidationError, match="cannot be hidden"):
        TemplateField.objects.create(template=tpl, key=key, label=key, hidden=True)
    assert tpl.fields.count() == 0


def test_other_keys_can_be_hidden():
    tpl = SheetTemplate.objects.create(contract=make_contract(), name="t")
    TemplateField(template=tpl, key="notes", label="Notes", hidden=True).full_clean()
    TemplateField.objects.create(template=tpl, key="notes", label="Notes", hidden=True)


def test_active_template_missing_a_locked_key_row_counts_as_hidden():
    from django.core.exceptions import ValidationError

    tpl = SheetTemplate.objects.create(contract=make_contract(), name="t", active=True)
    for key in ("level1", "subsystem", "asset_class"):
        TemplateField.objects.create(template=tpl, key=key, label=key)
    with pytest.raises(ValidationError, match="'result' cannot be hidden"):
        tpl.full_clean()
    TemplateField.objects.create(template=tpl, key="result", label="Result")
    tpl.full_clean()


def test_inactive_or_unsaved_template_is_not_checked():
    SheetTemplate(contract=make_contract(), name="new", active=True).full_clean()
    SheetTemplate.objects.create(contract=make_contract(), name="off").full_clean()


def test_workbook_copy_file_fields_default_empty():
    from sara.core.models import Round

    asset = make_asset()
    rnd = Round.objects.create(site=asset.site, contract=contract_for(asset.site), period_label="R9")
    copy = WorkbookCopy.objects.create(round=rnd, copy_number=1)
    assert not copy.file and copy.checksum == "" and copy.generated_at is None and copy.version == 1


def test_media_root_comes_from_environment(monkeypatch):
    import importlib

    from sara import settings as sara_settings

    monkeypatch.setenv("SARA_MEDIA_ROOT", "/tmp/sara-media-probe")
    try:
        assert str(importlib.reload(sara_settings).MEDIA_ROOT) == "/tmp/sara-media-probe"
        monkeypatch.delenv("SARA_MEDIA_ROOT")
        assert importlib.reload(sara_settings).MEDIA_ROOT.name == "media"
    finally:
        monkeypatch.delenv("SARA_MEDIA_ROOT", raising=False)
        importlib.reload(sara_settings)
