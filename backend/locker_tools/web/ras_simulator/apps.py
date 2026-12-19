import re

from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class RasSimulatorConfig(AppConfig):
    name = "locker_tools.web.ras_simulator"
    label = "ras_simulator"

    def ready(self):
        if not settings.RAS_SIMULATOR_ENABLED:
            return
        if len(settings.RAS_SIMULATOR_TOKEN) < 32:
            raise ImproperlyConfigured("RAS_SIMULATOR_TOKEN must contain at least 32 characters")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", settings.RAS_SIMULATOR_KEY):
            raise ImproperlyConfigured("RAS_SIMULATOR_KEY must be a 32-byte hexadecimal encryption key")
