"""The install's file storage: the normal folder storage, with every stored name made Windows-safe (4a6 2.5)."""
from django.core.files.storage import FileSystemStorage

from .filenames import safe_name, safe_path


class SaraStorage(FileSystemStorage):
    """Covers `FileField.save` (through `get_valid_name`) and a direct `default_storage.save(path, ...)`
    (through `get_available_name`), so no code path can write a name Windows refuses."""

    def get_valid_name(self, name):
        return safe_name(name)

    def get_available_name(self, name, max_length=None):
        return super().get_available_name(safe_path(name), max_length=max_length)
