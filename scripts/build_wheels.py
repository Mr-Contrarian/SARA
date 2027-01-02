"""Build the offline Windows package: `python scripts/build_wheels.py` (run on any machine with internet).

Downloads the pinned requirements for win_amd64 and Python 3.12 into dist/wheels, then zips the app plus the
wheels as dist/SARA-windows-<version>.zip (no .git, no media, no test output)."""
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
SKIP_DIRS = {".git", ".venv", "venv", "media", "out", "dist", "__pycache__", ".pytest_cache", "htmlcov", "backups",
             "staticfiles", ".mypy_cache"}
SKIP_SUFFIX = {".pyc", ".sarabackup"}
SKIP_FILES = {".env", ".coverage"}


def version():
    return re.search(r'__version__\s*=\s*"([^"]+)"', (ROOT / "sara" / "__init__.py").read_text()).group(1)


# Packages that only a Windows install needs. pip download for win_amd64 does not follow the environment markers of
# the pins (Django requires `tzdata; sys_platform == "win32"`, and the build machine is not Windows), so they are named
# here. Django's zoneinfo has no system time zone database on Windows without tzdata.
WINDOWS_ONLY = ("tzdata",)


def download_command(target):
    return [sys.executable, "-m", "pip", "download", "-r", str(ROOT / "requirements.txt"), *WINDOWS_ONLY,
            "-d", str(target), "--platform", "win_amd64", "--python-version", "3.12", "--implementation", "cp",
            "--only-binary=:all:"]


def download_wheels(target):
    target.mkdir(parents=True, exist_ok=True)
    subprocess.run(download_command(target), check=True)


def app_files(root=ROOT):
    """Every file that goes in the zip, as paths relative to root."""
    for path in sorted(Path(root).rglob("*")):
        rel = path.relative_to(root)
        if not path.is_file() or SKIP_DIRS & set(rel.parts) or path.suffix in SKIP_SUFFIX or path.name in SKIP_FILES:
            continue
        yield rel


def build(out_dir=DIST, wheels=None):
    out_dir = Path(out_dir)
    wheels = Path(wheels) if wheels is not None else out_dir / "wheels"
    zip_path = out_dir / f"SARA-windows-{version()}.zip"
    out_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in app_files():
            zf.write(ROOT / rel, (Path("SARA") / rel).as_posix())
        for wheel in sorted(wheels.glob("*")) if wheels.is_dir() else []:
            zf.write(wheel, (Path("SARA") / "wheels" / wheel.name).as_posix())
    return zip_path


if __name__ == "__main__":
    download_wheels(DIST / "wheels")
    print(build())
