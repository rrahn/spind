import os
import re

import pytest

from locker_tools.web.booking.code_system import LockUnknown
from locker_tools.web.ras_code_system import RasCodeSystem

API_KEY = os.environ.get("RAS_API_KEY", "")
BASE_URL = os.environ.get("RAS_BASE_URL") or "https://remote-locking.com/api"
# Replacing a code rotates a real test lock, so only a manually started run opts in.
ADVANCE = os.environ.get("RAS_LIVE_ADVANCE") == "true"
READ_LOCK = "394166"
ADVANCE_LOCK = "394168"

pytestmark = pytest.mark.skipif(not API_KEY, reason="Talks to the RAS test account; set RAS_API_KEY.")


class TestRasTestAccount:
    @pytest.fixture
    def ras(self) -> RasCodeSystem:
        return RasCodeSystem.connect(BASE_URL, API_KEY)

    def test_reads_a_four_digit_code_without_changing_it(self, ras: RasCodeSystem) -> None:
        code = ras.current_code(READ_LOCK)
        # Booleans only, so a failing assertion never prints a working lock code into CI logs.
        four_digits = re.fullmatch(r"[0-9]{4}", code) is not None
        unchanged = ras.current_code(READ_LOCK) == code

        assert four_digits, "the current code is not four digits"
        assert unchanged, "reading the code changed it"

    def test_lock_outside_the_account_is_unknown(self, ras: RasCodeSystem) -> None:
        with pytest.raises(LockUnknown):
            ras.current_code("1")

    @pytest.mark.skipif(not ADVANCE, reason="Rotates a real test-lock code; set RAS_LIVE_ADVANCE=true.")
    def test_replacement_becomes_the_current_code(self, ras: RasCodeSystem) -> None:
        original = ras.current_code(ADVANCE_LOCK)

        replacement = ras.new_code(ADVANCE_LOCK)
        four_digits = re.fullmatch(r"[0-9]{4}", replacement) is not None
        changed = replacement != original
        now_current = ras.current_code(ADVANCE_LOCK) == replacement

        assert four_digits, "the replacement is not four digits"
        assert changed, "the replacement equals the original code"
        assert now_current, "the replacement is not the current code"
