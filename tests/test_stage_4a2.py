"""Stage 4a2 refusals not covered elsewhere: site codes per client, severity rank and scale size, the schema guard."""
import importlib

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from sara.core.models import Client, Contract, SeverityLevel, SeverityScale, Site
from sara.core.tests.helpers import make_contract, make_site

pytestmark = pytest.mark.django_db


def test_site_code_is_unique_per_client_not_globally():
    a, b = make_contract(), make_contract()
    Site.objects.create(client=a.client, name="One", code="X1")
    Site.objects.create(client=b.client, name="Two", code="X1")  # another client may reuse the code
    with pytest.raises(IntegrityError), transaction.atomic():
        Site.objects.create(client=a.client, name="Three", code="X1")


def _scale(levels=0):
    contract = make_contract()
    scale = SeverityScale.objects.create(name="s", contract=contract)
    for i in range(levels):
        SeverityLevel.objects.create(scale=scale, rank=i + 1, name=f"L{i}")
    return scale


def test_rank_is_1_to_5_and_unique_per_scale():
    scale = _scale(1)
    with pytest.raises(ValidationError, match="Priority rank must be 1"):
        SeverityLevel(scale=scale, rank=6, name="x").clean()
    with pytest.raises(IntegrityError), transaction.atomic():
        SeverityLevel.objects.create(scale=scale, rank=6, name="x")  # the database refuses it as well
    with pytest.raises(IntegrityError), transaction.atomic():
        SeverityLevel.objects.create(scale=scale, rank=1, name="dup")
    SeverityLevel.objects.create(scale=scale, rank=3, name="skips ranks")  # ranks may skip


def test_a_scale_holds_at_most_five_levels():
    scale = _scale(5)
    with pytest.raises(ValidationError, match="A severity scale has at most 5 levels."):
        SeverityLevel(scale=scale, rank=2, name="sixth").clean()
    scale.full_clean()  # five is fine


def test_shipped_presets_are_ranked_and_the_new_preset_exists():
    presets = SeverityScale.objects.filter(is_preset=True)
    assert presets.count() == 4
    new = presets.get(name__startswith="Critical / Safety")
    assert [(lv.rank, lv.name) for lv in new.levels.all()][1] == (2, "Safety")
    assert all(1 <= lv.rank <= 5 for p in presets for lv in p.levels.all())


def test_schema_guard_refuses_when_sites_exist():
    mod = importlib.import_module("sara.core.migrations.0020_site_client_round_contract")
    from django.apps import apps

    make_site()
    with pytest.raises(RuntimeError, match="Stage 4a2 changes how sites and rounds link to contracts"):
        mod.refuse_when_rows_exist(apps, None)
    Site.objects.all().delete()
    Client.objects.all()  # an empty database passes the guard
    mod.refuse_when_rows_exist(apps, None)
