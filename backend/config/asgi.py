"""ASGI config for MediBook AI."""

import os

from django.core.asgi import get_asgi_application

env = os.environ.get("DJANGO_ENV", "development")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", f"config.settings.{env}")

application = get_asgi_application()
