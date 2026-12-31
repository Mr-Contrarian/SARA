import pytest

from sara.core import registry
from sara.modules.reports import api

pytestmark = pytest.mark.django_db


def test_reports_owns_no_tables_and_lists_providers():
    from django.apps import apps

    assert list(apps.get_app_config("reports").get_models()) == []
    assert api.report_providers() == registry.report_providers()
    assert [p["key"] for p in api.report_providers()] == ["asset_register", "assurance", "defects", "billing", "service_summary"]


def test_a_provider_with_unmet_needs_is_not_listed_and_404s(client, django_user_model, monkeypatch):
    user = django_user_model.objects.create_superuser("root")
    client.force_login(user)
    assert client.get("/reports/defects/").status_code == 200
    monkeypatch.setattr(registry, "report_providers", lambda: [
        dict(p, needs={"core": ["no_such_key"], "roles": []}) if p["key"] == "defects" else p
        for p in [q for m in registry.modules() for q in m["report_providers"]]])
    assert "defects" not in [p["key"] for p in api.available_providers(user)]
    assert client.get("/reports/defects/").status_code == 404
