"""Django settings for the Spotter weather-aware truck-routing API.

Production-safe by default: DEBUG is off unless explicitly enabled, the
secret key must come from the environment in production, and hosts /
trusted origins are environment-driven. See .env.example and the
"Production deployment" section of the README.
"""

import os
import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    """Read a boolean env var ('1'/'true'/'yes'/'on' are true)."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    """Read a comma-separated env var into a list of non-empty strings."""
    raw = os.environ.get(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


def resolve_secret_key(debug: bool, value: str | None,
                       allow_dev_fallback: bool | None = None) -> str:
    """Return the secret key, failing loudly in production if it is missing.

    A clearly-labelled development fallback is allowed only when DEBUG is
    on or while running the test suite, so a production process can never
    silently boot with a known key.
    """
    if value:
        return value
    if allow_dev_fallback is None:
        allow_dev_fallback = len(sys.argv) > 1 and sys.argv[1] == "test"
    if debug or allow_dev_fallback:
        return "dev-only-insecure-key-do-not-use-in-production"
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY environment variable is required when "
        "DJANGO_DEBUG is off. Generate one with: "
        'python -c "from django.core.management.utils import '
        'get_random_secret_key; print(get_random_secret_key())"'
    )


DEBUG = env_bool("DJANGO_DEBUG", default=False)
SECRET_KEY = resolve_secret_key(DEBUG, os.environ.get("DJANGO_SECRET_KEY"))

# Host validation: never '*' in production. Local defaults keep the
# assessment demo (runserver / Postman on this machine) working.
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "routing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # CORS for the separately-hosted frontend (public, read-only API; no
    # cookies/credentials). Restrict CORS_ALLOWED_ORIGINS in production.
    "routing.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    # CSRF middleware is on; only the public read-only API views are
    # exempt (they read no cookies and change no state).
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": []},
    }
]

# The API needs no database (data loads from CSV into memory); SQLite is
# configured only so Django system checks and tests run without setup.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True

# --------------------------------------------------------------------------
# Security headers / cookies (see `manage.py check --deploy`)
# --------------------------------------------------------------------------
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"
# Behind a TLS-terminating proxy these should be on; they are env-driven so
# the plain-HTTP local demo still works. Set DJANGO_SECURE_COOKIES=1 and
# DJANGO_SECURE_SSL_REDIRECT=1 (plus DJANGO_SECURE_HSTS_SECONDS) in real
# production. They default to on whenever DEBUG is off, except the SSL
# redirect/HSTS, which would break a plain-HTTP health check if the proxy
# is not terminating TLS yet.
SECURE_SESSION_COOKIE = env_bool("DJANGO_SECURE_COOKIES", default=not DEBUG)
SESSION_COOKIE_SECURE = SECURE_SESSION_COOKIE
CSRF_COOKIE_SECURE = SECURE_SESSION_COOKIE
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", default=False)
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_SECURE_HSTS_SECONDS", "0"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_SECONDS > 0
SECURE_HSTS_PRELOAD = env_bool("DJANGO_SECURE_HSTS_PRELOAD", default=False)
# Only trust X-Forwarded-Proto when a known proxy sets it.
if env_bool("DJANGO_TRUST_PROXY_SSL_HEADER", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Request-size guard: the API only accepts tiny JSON bodies.
DATA_UPLOAD_MAX_MEMORY_SIZE = 16 * 1024  # 16 KiB
FILE_UPLOAD_MAX_MEMORY_SIZE = 16 * 1024

# Simple in-memory rate limit for /api/routes/ and /api/heatmap/ (per IP).
# 0 disables it. See routing/ratelimit.py for its documented limits.
RATE_LIMIT_PER_MINUTE = int(os.environ.get("RATE_LIMIT_PER_MINUTE", "60"))

# CORS origins allowed to call the API from a browser. "*" suits the open
# demo (no credentials are used); set explicit origins in production.
CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "*")

# Upstream response caches (seconds): OSRM route alternatives and
# Open-Meteo forecasts are reused briefly so repeat/slider requests do
# not re-hit the free services.
ROUTE_CACHE_TTL_SECONDS = int(os.environ.get("ROUTE_CACHE_TTL_SECONDS", "900"))
WEATHER_CACHE_TTL_SECONDS = int(os.environ.get("WEATHER_CACHE_TTL_SECONDS", "600"))

# --------------------------------------------------------------------------
# Logging: structured-ish console lines, level from env, no secrets/PII.
# --------------------------------------------------------------------------
LOG_LEVEL = os.environ.get("DJANGO_LOG_LEVEL", "INFO").upper()
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
        },
    },
    "loggers": {
        "routing": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "django.request": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
    },
}
