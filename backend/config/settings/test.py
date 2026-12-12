"""Test settings for MediBook AI automated test suite."""

from .base import *  # noqa: F403

DEBUG = False

# Use fast in-memory SQLite for automated tests when no external Postgres server is running.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

JWT_AUTH_COOKIE_SECURE = False

# Disable throttling in general tests; throttling can be tested explicitly where needed.
REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_THROTTLE_RATES": {
        "anon": "1000/minute",
        "user": "1000/minute",
        "login": "1000/minute",
        "register": "1000/minute",
    },
}
