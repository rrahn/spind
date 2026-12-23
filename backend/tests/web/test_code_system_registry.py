from collections.abc import Mapping
from typing import Any

import pytest
from django.apps import apps
from django.core.management import CommandError, call_command

from locker_tools.web.apps import code_systems
from locker_tools.web.booking.models import Locker
from locker_tools.web.code_simulator.simulator import SimulatorCodeSystem
from locker_tools.web.code_system_registry import CodeSystemRegistry
from locker_tools.web.ras_code_system import RasCodeSystem


class TestCodeSystemRegistry:
    def test_selects_the_adapter_configured_for_the_locker(self) -> None:
        locker = Locker(code_system="SimulatorCodeSystem", lock_ref="123")

        assert isinstance(code_systems().get(locker.code_system), SimulatorCodeSystem)

    def test_rejects_a_duplicate_class_name_without_replacing_the_adapter(self) -> None:
        registry = CodeSystemRegistry()
        original = SimulatorCodeSystem(bytes(32))
        registry.register(original)

        with pytest.raises(ValueError, match="SimulatorCodeSystem"):
            registry.register(SimulatorCodeSystem(bytes(32)))
        assert registry.get("SimulatorCodeSystem") is original

    def test_startup_registers_ras_only_when_its_api_key_is_configured(self, settings: Any) -> None:
        assert "RasCodeSystem" not in code_systems()
        config = apps.get_app_config("web")
        settings.RAS_API_KEY = "test-only-not-a-ras-key"
        try:
            config.ready()
            assert isinstance(code_systems().get("RasCodeSystem"), RasCodeSystem)
        finally:
            settings.RAS_API_KEY = ""
            config.ready()

    @pytest.mark.django_db
    def test_startup_accepts_unassigned_lockers_and_rejects_unavailable_assignments(
        self, inventory: Mapping[str, object],
    ) -> None:
        locker = inventory["locker"]
        assert isinstance(locker, Locker)
        call_command("check_code_systems")

        locker.code_system = "SimulatorCodeSystem"
        locker.save(update_fields=["code_system"])
        call_command("check_code_systems")

        locker.code_system = "RasCodeSystem"
        locker.save(update_fields=["code_system"])
        with pytest.raises(CommandError, match="RasCodeSystem"):
            call_command("check_code_systems")
