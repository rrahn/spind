import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import mock
from uuid import uuid4

import pytest
from cryptography.exceptions import InvalidTag
from django.apps import apps
from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError, close_old_connections, connection
from django.test import Client

from locker_tools.web.ras_simulator.api import decrypt
from locker_tools.web.ras_simulator.models import SimulatedLock

TOKEN = "t" * 40
KEY = secrets.token_hex(32)
AUTH = {"HTTP_AUTHORIZATION": f"Bearer {TOKEN}"}


@pytest.fixture
def simulator(settings):
    settings.RAS_SIMULATOR_ENABLED = True
    settings.RAS_SIMULATOR_TOKEN = TOKEN
    settings.RAS_SIMULATOR_KEY = KEY
    return settings


def request_code(uid, **headers):
    return Client().post(f"/api/v1/ras-simulator/locks/{uid}/code", **headers)


class TestConfiguration:
    def ready(self):
        apps.get_app_config("ras_simulator").ready()

    def test_disabled_by_default_and_not_routed(self, settings, db):
        settings.RAS_SIMULATOR_ENABLED = False
        self.ready()
        assert request_code("locker-1", **AUTH).status_code == 404
        assert Client().get("/api/v1/ras-simulator/locks/locker-1/code", **AUTH).status_code == 404

    def test_rejects_short_token(self, simulator):
        simulator.RAS_SIMULATOR_TOKEN = "short"
        with pytest.raises(ImproperlyConfigured, match="TOKEN"):
            self.ready()

    def test_rejects_malformed_key(self, simulator):
        simulator.RAS_SIMULATOR_KEY = "not-hex"
        with pytest.raises(ImproperlyConfigured, match="KEY"):
            self.ready()

    def test_accepts_complete_configuration(self, simulator):
        self.ready()


@pytest.mark.django_db
class TestEndpointContract:
    @pytest.mark.parametrize("headers", [{}, {"HTTP_AUTHORIZATION": "Bearer wrong-token"}])
    def test_rejects_missing_or_wrong_token(self, simulator, headers):
        response = request_code("locker-1", **headers)
        assert response.status_code == 401
        assert response.json()["code"] == "UNAUTHORISED"
        assert response["Cache-Control"] == "no-store"

    @pytest.mark.parametrize("uid", ["bad.id", "a" * 81])
    def test_rejects_invalid_uid(self, simulator, uid):
        response = request_code(uid, **AUTH)
        assert response.status_code == 422
        assert response.json()["code"] == "INVALID_LOCKER_UID"

    def test_only_post_is_allowed(self, simulator):
        assert Client().get("/api/v1/ras-simulator/locks/locker-1/code", **AUTH).status_code == 405

    @pytest.mark.parametrize("path", ["allocations", "rotate", "reveal"])
    def test_removed_endpoints_stay_absent(self, simulator, path):
        assert Client().post(f"/api/v1/ras-simulator/locks/locker-1/{path}", **AUTH).status_code == 404

    def test_success_shape_and_headers(self, simulator):
        uid = str(uuid4())
        response = request_code(uid, **AUTH)
        assert response.status_code == 200
        assert response["Cache-Control"] == "no-store"
        assert response["X-RAS-Simulator"] == "true"
        body = response.json()
        assert sorted(body) == ["code", "lockerUid"]
        assert body["lockerUid"] == uid
        assert len(body["code"]) == 6 and body["code"].isdigit()

    def test_storage_failure_is_explicit_and_opaque(self, simulator):
        with mock.patch.object(SimulatedLock.objects, "bulk_create", side_effect=DatabaseError("private storage details")):
            response = request_code("locker-1", **AUTH)
        assert response.status_code == 500
        assert response.json()["code"] == "SIMULATOR_FAILED"
        assert "private storage details" not in response.content.decode()


@pytest.mark.django_db
class TestPersistence:
    def test_new_request_replaces_code_and_stores_it_encrypted(self, simulator):
        uid = str(uuid4())
        first = request_code(uid, **AUTH).json()["code"]
        second = request_code(uid, **AUTH).json()["code"]
        assert second != first
        lock = SimulatedLock.objects.get(pk=uid)
        assert lock.version == 2
        assert second not in lock.encrypted_code
        assert decrypt(lock.encrypted_code, bytes.fromhex(KEY), uid) == second

    def test_ciphertext_is_bound_to_its_uid(self, simulator):
        uid = str(uuid4())
        request_code(uid, **AUTH)
        stored = SimulatedLock.objects.get(pk=uid).encrypted_code
        with pytest.raises(InvalidTag):
            decrypt(stored, bytes.fromhex(KEY), "other-uid")

    def test_uids_are_independent(self, simulator):
        uid, other = str(uuid4()), str(uuid4())
        request_code(uid, **AUTH)
        request_code(uid, **AUTH)
        request_code(other, **AUTH)
        assert SimulatedLock.objects.get(pk=uid).version == 2
        assert SimulatedLock.objects.get(pk=other).version == 1

    def test_malformed_ciphertext_fails_opaquely(self, simulator):
        SimulatedLock.objects.create(lock_id="locker-1", encrypted_code="not-base64")
        response = request_code("locker-1", **AUTH)
        assert response.status_code == 500
        assert response.json()["code"] == "SIMULATOR_FAILED"
        assert response["Cache-Control"] == "no-store"

    def test_rotated_key_fails_explicitly(self, simulator):
        uid = str(uuid4())
        request_code(uid, **AUTH)
        simulator.RAS_SIMULATOR_KEY = secrets.token_hex(32)
        assert request_code(uid, **AUTH).json()["code"] == "SIMULATOR_FAILED"


@pytest.mark.django_db(transaction=True)
class TestConcurrency:
    def test_concurrent_requests_are_serialised_without_lost_updates(self, simulator):
        assert connection.vendor == "postgresql"
        uid = str(uuid4())
        workers = 10
        barrier = Barrier(workers)

        def contend(_):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return request_code(uid, **AUTH).status_code
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=workers) as executor:
            statuses = list(executor.map(contend, range(workers)))
        assert statuses == [200] * workers
        assert SimulatedLock.objects.get(pk=uid).version == workers
