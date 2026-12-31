"""Stage 4a3: demo reset removes a customer template (and its file) held on the demo client.

Lives under tests/ because a template is customer_reports data; sara.demo's own tests may import only api modules.
"""
import io
from pathlib import Path

import pytest
from django.core.management import call_command

from sara.core.models import Client
from sara.demo import generator
from sara.modules.customer_reports.models import CustomerTemplate
from sara.modules.customer_reports.tests.helpers import make_template

pytestmark = pytest.mark.django_db


def test_reset_with_a_customer_template_on_the_demo_client_removes_it_and_its_file(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    call_command("sara_demo", "--seed", "1", stdout=io.StringIO())
    tpl = make_template(client=Client.objects.get(code="DEMO"), name="Demo reset template")
    path = Path(tpl.file.path)
    assert path.exists()
    generator.reset()  # the template protects its client, so reset must remove it first
    assert not CustomerTemplate.objects.exists() and not path.exists()
    assert not Client.objects.filter(code="DEMO").exists()
