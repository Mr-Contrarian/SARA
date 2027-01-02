"""Stage 4b-2 section 1.8: rate lines and contract labour rates on the shell."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.core.tests.helpers import make_contract

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("url", ["/pricing/rate-lines/", "/pricing/contract-labour-rates/"])
def test_screens_open_with_and_without_contract_filter(client, url):
    user = get_user_model().objects.create_user("u-coord", password="x")
    user.groups.add(Group.objects.get(name="Coordinator"))
    client.force_login(user)
    contract = make_contract("R3")
    assert client.get(f"{url}?contract={contract.pk}").status_code == 200
    assert client.get(url).status_code == 200


@pytest.mark.parametrize("url", ["/pricing/rate-lines/", "/pricing/contract-labour-rates/"])
def test_screens_refuse_a_user_without_permission(client, url):
    client.force_login(get_user_model().objects.create_user("nobody", password="x"))
    assert client.get(url).status_code == 403
