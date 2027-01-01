import pytest
from django.apps import apps

from sara.core import registry

pytestmark = pytest.mark.django_db


def test_registry_lists_modules_in_installed_apps_order():
    labels = [m["label"] for m in registry.modules()]
    assert labels == ["class_library", "work_order_rules", "rounds", "returns", "pricing", "quotes", "billing", "reports", "customer_reports", "register_import", "completed_import", "reference_import", "packages"]


def test_every_module_declares_the_full_shape():
    for entry in registry.modules():
        assert set(entry) >= {"name", "menu", "help_pages", "report_providers", "exception_providers", "help_key"}
        assert entry["name"] and entry["help_pages"]
        assert entry["help_key"] == f"{entry['help_pages'][0]}.overview"


def test_core_config_has_no_module_declaration():
    assert getattr(apps.get_app_config("core"), "sara_module", None) is None


def test_providers_declared():
    assert [p["key"] for p in registry.report_providers()] == ["asset_register", "assurance", "defects", "billing", "service_summary"]
    assert registry.exception_providers() == []  # unpriced is billing's since 4a5-1f; the interface stays
