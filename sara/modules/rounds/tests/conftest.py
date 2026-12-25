import pytest


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    """Every rounds test writes workbooks into its own temporary folder."""
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT
