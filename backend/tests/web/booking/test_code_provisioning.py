from datetime import timedelta
from typing import Any

import pytest
from django.utils import timezone

from locker_tools.web.apps import code_systems
from locker_tools.web.booking.code_provisioning import mark_stalled_codes, provision_code
from locker_tools.web.booking.models import Locker, LockerCodeChangeStatus

pytestmark = pytest.mark.django_db


class TestMarkStalledCodes:
    """A code change that never answered becomes an error for staff; nothing else is touched."""

    @staticmethod
    def code_change(locker: Locker, status: str, minutes_ago: int) -> None:
        LockerCodeChangeStatus.objects.create(
            locker=locker, status=status, started_at=timezone.now() - timedelta(minutes=minutes_ago),
        )

    def test_stalled_pending_code_change_becomes_an_error(self, inventory: dict[str, Any]) -> None:
        self.code_change(inventory["locker"], "pending", minutes_ago=6)

        assert mark_stalled_codes() == 1

        change = LockerCodeChangeStatus.objects.get(locker=inventory["locker"])
        assert change.status == "error"
        assert "stalled" in change.error_message

    @pytest.mark.parametrize(("status", "minutes_ago"), [("pending", 1), ("ready", 60), ("error", 60)])
    def test_leaves_fresh_and_finished_code_changes_alone(
        self, inventory: dict[str, Any], status: str, minutes_ago: int,
    ) -> None:
        self.code_change(inventory["locker"], status, minutes_ago=minutes_ago)

        assert mark_stalled_codes() == 0

        change = LockerCodeChangeStatus.objects.get(locker=inventory["locker"])
        assert (change.status, change.error_message) == (status, "")

    def test_late_answer_after_the_sweep_keeps_the_error(self, inventory: dict[str, Any]) -> None:
        Locker.objects.filter(pk=inventory["locker"].pk).update(code_system="SimulatorCodeSystem", lock_ref="sim-1")
        code_systems().get("SimulatorCodeSystem").provision_lock("sim-1")  # type: ignore[attr-defined]
        self.code_change(inventory["locker"], "pending", minutes_ago=6)
        mark_stalled_codes()

        provision_code(inventory["locker"].pk)

        assert LockerCodeChangeStatus.objects.get(locker=inventory["locker"]).status == "error"
