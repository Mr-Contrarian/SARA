"""Stage 4a5-2 section 6: the customer fill uses the register filters."""
import pytest

from sara.core.models import AssetClass, ClassGroup
from sara.core.tests.helpers import make_asset, make_contract, make_site
from sara.modules.customer_reports import rows

pytestmark = pytest.mark.django_db


@pytest.fixture
def site():
    site = make_site(make_contract())
    cam = AssetClass.objects.get_or_create(group=ClassGroup.objects.get(name="CCTV"), name="Cam")[0]
    site.a = make_asset(site, asset_class=cam, values={"manufacturer": "Axis Comms"})
    make_asset(site, asset_class=cam, values={"manufacturer": "Bosch"})
    site.c = make_asset(site, asset_class=cam, values={"manufacturer": "axis"})
    return site


def test_customer_fill_rows_use_the_same_filters(site):
    got = rows.asset_register(site.pk, asset_filters={"make": "axis"})
    assert {r["asset_ref"] for r in got.rows} == {site.a.asset_ref, site.c.asset_ref}
    assert len(rows.asset_register(site.pk).rows) == 3
