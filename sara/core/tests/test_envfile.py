"""Stage 4a6 section 1: settings from an env file, and stored files served on a local install."""
import pytest
from django.contrib.auth import get_user_model

from sara import envfile


def test_parse_ignores_comments_and_blanks():
    text = "\n# a comment\n\nA=1\n  B = two words  \nexport C=3\nnoequals\n=novalue\n"
    assert envfile.parse(text) == {"A": "1", "B": "two words", "C": "3"}


def test_parse_keeps_windows_paths_and_strips_matching_quotes():
    text = 'P=C:\\Users\\me\\SARA\\data\nQ="quoted value"\nR=\'single\'\nS="mismatch\'\nU=a=b\n'
    assert envfile.parse(text) == {
        "P": "C:\\Users\\me\\SARA\\data", "Q": "quoted value", "R": "single", "S": "\"mismatch'", "U": "a=b"}


def test_load_real_environment_wins(tmp_path):
    f = tmp_path / "sara.env"
    f.write_text("\ufeffKEEP=file\nNEW=file\n", encoding="utf-8")  # PowerShell may write a BOM
    environ = {"SARA_ENV_FILE": str(f), "KEEP": "real"}
    added = envfile.load(environ)
    assert environ["KEEP"] == "real"
    assert environ["NEW"] == "file"
    assert added == {"NEW": "file"}


def test_load_without_env_file_does_nothing():
    environ = {}
    assert envfile.load(environ) == {}
    assert environ == {}


def test_load_missing_file_is_a_plain_error(tmp_path):
    with pytest.raises(RuntimeError, match="does not exist"):
        envfile.load({"SARA_ENV_FILE": str(tmp_path / "nope.env")})


def test_settings_read_the_optional_keys(tmp_path):
    """A fresh interpreter reading the settings picks the env file's values up (and the defaults when absent)."""
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    f = tmp_path / "sara.env"
    f.write_text(
        "SARA_MEDIA_ROOT=%s\nSARA_BACKUP_KEEP=5\nSARA_PG_BIN=%s\nSARA_LOCAL=1\nDEBUG=0\n"
        % (tmp_path / "data" / "media", tmp_path / "pg"), encoding="utf-8")
    code = ("import json;from django.conf import settings as s;"
            "print(json.dumps([str(s.SARA_BACKUP_DIR), s.SARA_BACKUP_KEEP, s.SARA_PG_BIN, s.SARA_LOCAL, s.DEBUG]))")
    env = {k: v for k, v in os.environ.items()
           if k not in ("SARA_MEDIA_ROOT", "SARA_BACKUP_DIR", "SARA_BACKUP_KEEP", "SARA_PG_BIN", "SARA_LOCAL", "DEBUG")}
    env.update(SARA_ENV_FILE=str(f), DJANGO_SETTINGS_MODULE="sara.settings")
    out = subprocess.run([sys.executable, "-c", code], cwd=root, env=env, capture_output=True, text=True, check=True)
    backup_dir, keep, pg_bin, local, debug = json.loads(out.stdout.strip().splitlines()[-1])
    assert backup_dir == str(tmp_path / "data" / "backups")  # default: beside the media folder
    assert (keep, pg_bin, local, debug) == (5, str(tmp_path / "pg"), True, False)


@pytest.mark.django_db
def test_local_media_needs_sara_local_and_a_login(client, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    (tmp_path / "hello.txt").write_text("hi")
    settings.SARA_LOCAL = True
    assert client.get("/media/hello.txt").status_code == 302  # login required
    get_user_model().objects.create_user("u", password="pw-long-enough-1")
    client.login(username="u", password="pw-long-enough-1")
    resp = client.get("/media/hello.txt")
    assert resp.status_code == 200 and b"".join(resp.streaming_content) == b"hi"
    settings.SARA_LOCAL = False
    assert client.get("/media/hello.txt").status_code == 404
