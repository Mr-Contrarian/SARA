import pytest
from django.db import IntegrityError, transaction

from sara.core.tests.helpers import make_asset, make_contract
from sara.modules.rounds import api
from sara.modules.rounds.models import CopyAsset, SheetTemplate, TemplateField, WorkbookCopy

pytestmark = pytest.mark.django_db


def test_catalogue_keys_fixed():
    keys = api.catalogue_keys()
    assert "result" in keys and "asset_class" in keys and len(keys) == len(set(keys)) == 18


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
    rnd = Round.objects.create(site=asset.site, period_label="R1")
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
    rnd = Round.objects.create(site=asset.site, period_label="R2")
    copy_id = api.create_copy(rnd.pk, 1)
    copy = WorkbookCopy.objects.get(pk=copy_id)
    assert (copy.round_id, copy.copy_number, copy.status, copy.version) == (rnd.pk, 1, "issued", 1)
    with pytest.raises(ValidationError):
        api.create_copy(rnd.pk, 1)
