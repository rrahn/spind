import re

import pytest
from django.db import OperationalError, connection
from django.test import Client
from django.urls import Resolver404, resolve

from locker_tools.web.booking.code_system import CodeSystemUnavailable, LockUnknown, OutcomeUnknown
from locker_tools.web.code_simulator.models import SimulatedLock
from locker_tools.web.code_simulator.simulator import SimulatorCodeSystem


class TestSimulatorHTTPExposure:
    def test_legacy_route_is_not_registered(self) -> None:
        path = "/api/v1/ras-simulator/locks/123/code"

        with pytest.raises(Resolver404):
            resolve(path)
        assert Client().post(path).status_code == 404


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

    def test_unreadable_stored_code_is_reported_as_unavailable_and_left_unchanged(self) -> None:
        SimulatorCodeSystem(bytes(32)).provision_lock("123")
        sealed_with_another_key = SimulatorCodeSystem(b"k" * 32)

        with pytest.raises(CodeSystemUnavailable):
            sealed_with_another_key.current_code("123")
        with pytest.raises(CodeSystemUnavailable):
            sealed_with_another_key.new_code("123")

        adapter = SimulatorCodeSystem(bytes(32))
        for corrupted in ["not-base64", "é"]:
            SimulatedLock.objects.filter(lock_ref="123").update(encrypted_code=corrupted)
            with pytest.raises(CodeSystemUnavailable):
                adapter.current_code("123")
            with pytest.raises(CodeSystemUnavailable):
                adapter.new_code("123")
        assert SimulatedLock.objects.get(lock_ref="123").generation == 0

    def test_database_failure_before_saving_is_retryable_and_changes_nothing(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        adapter = SimulatorCodeSystem(bytes(32))
        adapter.provision_lock("123")
        original = adapter.current_code("123")

        def fail_saving(*args: object, **kwargs: object) -> None:
            raise OperationalError("connection lost")

        monkeypatch.setattr(SimulatedLock, "save", fail_saving)
        with pytest.raises(CodeSystemUnavailable):
            adapter.new_code("123")
        monkeypatch.undo()
        assert adapter.current_code("123") == original


@pytest.mark.django_db(transaction=True)
class TestSimulatorCommit:
    def test_database_failure_while_committing_a_saved_code_has_an_unknown_outcome(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        adapter = SimulatorCodeSystem(bytes(32))
        adapter.provision_lock("123")

        def fail_committing() -> None:
            raise OperationalError("connection lost while committing")

        monkeypatch.setattr(connection, "_commit", fail_committing)
        with pytest.raises(OutcomeUnknown):
            adapter.new_code("123")
