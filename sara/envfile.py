"""Read KEY=VALUE lines from the file named by SARA_ENV_FILE (stage 4a6 section 1).

Plain text, no dependency: blank lines and lines starting with # are ignored, a value may be wrapped in
matching single or double quotes, and nothing is unescaped (Windows paths keep their backslashes).
Real environment variables always win over the file."""
import os
from pathlib import Path


def parse(text: str) -> dict:
    found = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if key.startswith("export "):
            key = key[7:].strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if key:
            found[key] = value
    return found


def load(environ=None) -> dict:
    """Put the file's values into `environ` (default os.environ) where no real value exists. Returns what was added."""
    environ = os.environ if environ is None else environ
    name = environ.get("SARA_ENV_FILE")
    if not name:
        return {}
    path = Path(name)
    if not path.is_file():
        raise RuntimeError(f"SARA_ENV_FILE is set to {name} but that file does not exist.")
    added = {}
    for key, value in parse(path.read_text(encoding="utf-8-sig")).items():  # -sig: PowerShell may write a BOM
        if key not in environ:
            environ[key] = value
            added[key] = value
    return added
