import io
from datetime import timedelta
from typing import Any

import pytest
from django.core.management import call_command
from django.utils import timezone

from locker_tools.web.booking.models import LockerCodeChangeStatus

pytestmark = pytest.mark.django_db


class TestMarkStalledCodesCommand:
    def test_reports_how_many_code_changes_it_marked(self, inventory: dict[str, Any]) -> None:
        LockerCodeChangeStatus.objects.create(
            locker=inventory["locker"], status="pending", started_at=timezone.now() - timedelta(minutes=6),
        )
        out = io.StringIO()

        call_command("mark_stalled_codes", stdout=out)

        assert "1 stalled" in out.getvalue()
