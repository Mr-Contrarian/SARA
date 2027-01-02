"""SARA settings. Configuration comes from the environment; nothing secret is committed."""
import os
from pathlib import Path

import dj_database_url

from sara import envfile

envfile.load()  # SARA_ENV_FILE (stage 4a6): KEY=VALUE lines; real environment variables win

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-key-change-me")
DEBUG = os.environ.get("DEBUG", "1") == "1"
ALLOWED_HOSTS = [h for h in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",") if h]

# Core first, then the modules (registry order), then the demo generator.
INSTALLED_APPS = [
    "sara.core",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "sara.modules.class_library",
    "sara.modules.work_order_rules",
    "sara.modules.rounds",
    "sara.modules.returns",
    "sara.modules.pricing",
    "sara.modules.quotes",
    "sara.modules.billing",
    "sara.modules.reports",
    "sara.modules.customer_reports",
    "sara.modules.register_import",
    "sara.modules.completed_import",
    "sara.modules.reference_import",
    "sara.modules.packages",
    "sara.demo",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "sara.core.middleware.AuditUserMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "sara.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "sara.core.context.shell",
            ],
        },
    },
]

WSGI_APPLICATION = "sara.wsgi.application"

DATABASES = {
    "default": dj_database_url.config(default="postgres:///sara", conn_max_age=0),
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-au"
TIME_ZONE = "Australia/Perth"
USE_I18N = False
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = Path(os.environ.get("SARA_MEDIA_ROOT") or BASE_DIR / "media")
STORAGES = {
    "default": {"BACKEND": "sara.core.storage.SaraStorage"},  # Windows-safe stored names (stage 4a6 2.5)
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# Windows laptop install (stage 4a6): one user on 127.0.0.1 with DEBUG=0 still serves static and media files
# (`runserver 127.0.0.1:8100 --noreload --insecure`; login stays required for media).
SARA_LOCAL = os.environ.get("SARA_LOCAL", "0") == "1"

# Backups (stage 4a6 section 2). The folder defaults to `backups` beside the media folder.
SARA_BACKUP_DIR = Path(os.environ.get("SARA_BACKUP_DIR") or MEDIA_ROOT.parent / "backups")
SARA_BACKUP_KEEP = int(os.environ.get("SARA_BACKUP_KEEP") or 14)
SARA_PG_BIN = os.environ.get("SARA_PG_BIN", "")  # folder with pg_dump, pg_restore, psql; empty = found on PATH

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "/accounts/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/accounts/login/"

# The install's company name, shown in the shell header (spec 11c rule 1). Empty hides it.
SARA_COMPANY_NAME = os.environ.get("SARA_COMPANY_NAME", "")

# GST rate used by the Billing Report (stage 4 brief 4.5).
SARA_GST_RATE = os.environ.get("SARA_GST_RATE", "0.10")

# The user guide (spec 12) ships in the repo and works offline.
GUIDE_DIR = BASE_DIR / "docs" / "guide"
