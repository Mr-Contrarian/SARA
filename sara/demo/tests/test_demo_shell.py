"""Stage 3a acceptance 2: a Coordinator on the demo sees five sections and the demo's rounds."""
import io
import re

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import Client

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


def test_coordinator_home_on_demo(tmp_path):
    call_command("sara_demo", "--seed", "1", stdout=io.StringIO())
    call_command("sara_demo_round", "--seed", "1", "--out", str(tmp_path / "out"), stdout=io.StringIO())
    user = get_user_model().objects.create_user("coord", password="pw-for-tests-1")
    user.groups.add(Group.objects.get(name="Coordinator"))
    client = Client()
    client.force_login(user)
    page = client.get("/").content.decode()
    tiles = re.findall(r'class="section-tile" data-section="(\w+)"', page)
    assert tiles == ["setup", "contracts", "rounds", "returns", "reports"]  # no Quotes tile until 4c (no /admin/ links)
    assert "2027" in client.get("/rounds/").content.decode()
