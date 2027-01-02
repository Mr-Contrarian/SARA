"""Stage 4b-2 section 1.9: sheet templates and their columns on the shell."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.core.tests.helpers import make_contract
from sara.modules.rounds import api
from sara.modules.rounds.models import TemplateField

pytestmark = pytest.mark.django_db


def login(client):
    user = get_user_model().objects.create_user("u-coord", password="x")
    user.groups.add(Group.objects.get(name="Coordinator"))
    client.force_login(user)


def test_template_screens_open_and_list_columns(client):
    login(client)
    tid = api.default_template(make_contract("T9").pk)
    assert client.get("/rounds/templates/").status_code == 200
    assert "Columns of" in client.get(f"/rounds/templates/{tid}/columns/").content.decode()
    assert TemplateField.objects.filter(template_id=tid).count() > 2


def test_template_columns_404_for_unknown_template(client):
    login(client)
    assert client.get("/rounds/templates/99999/columns/").status_code == 404
