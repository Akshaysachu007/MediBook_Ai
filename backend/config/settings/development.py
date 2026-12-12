"""Development settings for MediBook AI."""

from .base import *  # noqa: F403
from .base import LOGGING, config

DEBUG = config("DJANGO_DEBUG", default=True, cast=bool)

JWT_AUTH_COOKIE_SECURE = config("JWT_AUTH_COOKIE_SECURE", default=False, cast=bool)

# Development logging: more verbose app logs
LOGGING["loggers"]["apps"]["level"] = config("APP_LOG_LEVEL", default="DEBUG")
