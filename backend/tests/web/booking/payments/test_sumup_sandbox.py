import os
from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone
from sumup import Sumup

from locker_tools.web.booking.payments import SumUpPaymentProvider

API_KEY = os.environ.get("SUMUP_API_KEY", "")
MERCHANT_CODE = os.environ.get("SUMUP_MERCHANT_CODE", "")

pytestmark = pytest.mark.skipif(
    not (API_KEY and MERCHANT_CODE), reason="Talks to the SumUp sandbox; set SUMUP_API_KEY and SUMUP_MERCHANT_CODE.",
)


class TestSumUpSandbox:
    def test_started_payment_is_found_again_by_its_reference(self) -> None:
        with Sumup(api_key=API_KEY, timeout=10) as client:
            provider = SumUpPaymentProvider(client.checkouts, MERCHANT_CODE)
            reference = f"spind-smoke-{uuid4()}"
            payment = provider.start_payment(
                reference, 100, "EUR", valid_until=timezone.now() + timedelta(minutes=15),
                description="Spind sandbox smoke test", redirect_url="https://spind.example.invalid/konto",
            )
            try:
                assert payment.pay_url.startswith("https://")
                assert provider.find_payment(reference) == payment
                assert provider.start_payment(
                    reference, 100, "EUR", valid_until=timezone.now() + timedelta(minutes=15),
                    description="Spind sandbox smoke test", redirect_url="https://spind.example.invalid/konto",
                ) == payment
            finally:
                client.checkouts.deactivate(payment.id)
