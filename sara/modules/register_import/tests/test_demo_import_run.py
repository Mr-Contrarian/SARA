"""4a12 C5: the demo_import_run command stages a run whose Resolve screen has every open table."""
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from sara.core.tests.helpers import make_contract, make_site
from sara.modules.register_import.models import ImportRun

from .test_screens import user_in

pytestmark = pytest.mark.django_db


def test_demo_import_run_stages_a_run_with_every_open_table(client, settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    make_site(client=make_contract().client, code="DEMO-S1")
    call_command("demo_import_run")
    run = ImportRun.objects.get()
    client.force_login(user_in("Coordinator"))
    page = client.get(f"/register-import/{run.pk}/resolve/").content.decode()
    for table in ("resolve-subsystems", "resolve-classes", "resolve-items", "resolve-makes"):
        assert f'id="{table}"' in page, table
    assert page.count("data-alias-toggle") == 2 and "Show classes" in page


def test_demo_import_run_needs_the_site():
    with pytest.raises(CommandError):
        call_command("demo_import_run")
