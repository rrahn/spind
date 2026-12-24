from django.apps import AppConfig, apps
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils.crypto import salted_hmac

from .code_system_registry import CodeSystemRegistry


class WebConfig(AppConfig):
    name = "locker_tools.web"
    code_systems: CodeSystemRegistry

    def ready(self) -> None:
        self.code_systems = CodeSystemRegistry()
        if settings.CODE_SIMULATOR_ENABLED:
            from .code_simulator.simulator import SimulatorCodeSystem

            key = salted_hmac("locker_tools.code_simulator", "", algorithm="sha256").digest()
            self.code_systems.register(SimulatorCodeSystem(key))
        if settings.RAS_API_KEY:
            from .ras_code_system import RasCodeSystem

            self.code_systems.register(RasCodeSystem.connect(settings.RAS_BASE_URL, settings.RAS_API_KEY))


def code_systems() -> CodeSystemRegistry:
    config = apps.get_app_config("web")
    if not isinstance(config, WebConfig):
        raise ImproperlyConfigured("The locker web app must use WebConfig.")
    return config.code_systems
