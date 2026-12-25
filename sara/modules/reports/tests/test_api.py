import pytest

from sara.core import registry
from sara.modules.reports import api

pytestmark = pytest.mark.django_db


def test_reports_owns_no_tables_and_lists_providers():
    from django.apps import apps

    assert list(apps.get_app_config("reports").get_models()) == []
    assert api.report_providers() == registry.report_providers() == []
