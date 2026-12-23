import re

import pytest

from locker_tools.web.booking.code_system import LockUnknown
from locker_tools.web.code_simulator.simulator import SimulatorCodeSystem


@pytest.mark.django_db
class TestSimulatorCodeSystem:
    def test_unprovisioned_lock_cannot_be_read_or_changed(self) -> None:
        adapter = SimulatorCodeSystem(bytes(32))

        with pytest.raises(LockUnknown):
            adapter.current_code("missing")
        with pytest.raises(LockUnknown):
            adapter.new_code("missing")

    def test_replacement_survives_a_new_instance_and_reprovisioning(self) -> None:
        adapter = SimulatorCodeSystem(bytes(32))
        adapter.provision_lock("123")

        assert re.fullmatch(r"[0-9]{4}", adapter.current_code("123"))
        replacement = adapter.new_code("123")
        assert re.fullmatch(r"[0-9]{4}", replacement)

        other_instance = SimulatorCodeSystem(bytes(32))
        other_instance.provision_lock("123")
        assert other_instance.current_code("123") == replacement
