"""The asset Move to... impact step shows rule coverage changes from this module (registry move_impact)."""
from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.core.models import ClassGroup, Location
from sara.core.tests.helpers import contract_for, freq, make_asset, make_site
from sara.modules.work_order_rules import api

pytestmark = pytest.mark.django_db


def test_move_impact_step_lists_rules(client):
    user = get_user_model().objects.create_user("mv", password="***")
    user.groups.add(Group.objects.get(name="Admin"))
    client.force_login(user)
    site = make_site()
    a_loc = Location.objects.create(site=site, level1="Block A")
    b_loc = Location.objects.create(site=site, level1="Block B")
    api.upsert_rule(contract_id=contract_for(site).pk, site_id=site.pk, class_group_id=ClassGroup.objects.get(
        name="CCTV").pk, frequency_id=freq("6M").pk, valid_from=date(2020, 1, 1), scope_location_ids=[a_loc.pk])
    asset = make_asset(site=site, location=a_loc)
    html = client.get(f"/contracts/assets/{asset.pk}/move/", {"to": b_loc.pk}).content.decode()
    assert "stop covering" in html and "Block A" in html and "Confirm move" in html
