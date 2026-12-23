from typing import Any

import pytest
from django.apps import apps
from django.core.exceptions import ImproperlyConfigured

from locker_tools.web.booking.payments import ProviderUnavailable, SumUpPaymentProvider, payment_provider


@pytest.fixture
def sumup(settings: Any) -> Any:
    settings.PAYMENT_PROVIDER = "sumup"
    settings.SUMUP_API_KEY = "sup_sk_test-only"
    settings.SUMUP_MERCHANT_CODE = "MTEST"
    return settings


class TestPaymentProviderSelection:
    def test_configured_sumup_account_is_the_provider(self, sumup: Any) -> None:
        provider = payment_provider()

        assert isinstance(provider, SumUpPaymentProvider)
        assert provider.merchant_code == "MTEST"

    def test_requests_share_one_client_per_account(self, sumup: Any) -> None:
        first = payment_provider()

        assert payment_provider() is first
        sumup.SUMUP_MERCHANT_CODE = "MOTHER"
        assert payment_provider() is not first

    @pytest.mark.parametrize("missing", ["SUMUP_API_KEY", "SUMUP_MERCHANT_CODE"])
    def test_missing_sumup_account_makes_payments_unavailable(self, sumup: Any, missing: str) -> None:
        setattr(sumup, missing, "")

        with pytest.raises(ProviderUnavailable):
            payment_provider()

    def test_unknown_provider_is_a_configuration_error(self, sumup: Any) -> None:
        sumup.PAYMENT_PROVIDER = "fake"

        with pytest.raises(ImproperlyConfigured):
            payment_provider()


class TestStartupConfiguration:
    def ready(self) -> None:
        apps.get_app_config("booking").ready()

    @pytest.mark.parametrize("missing", ["SUMUP_API_KEY", "SUMUP_MERCHANT_CODE"])
    def test_production_refuses_to_start_without_a_sumup_account(self, sumup: Any, missing: str) -> None:
        sumup.DEBUG = False
        setattr(sumup, missing, "")

        with pytest.raises(ImproperlyConfigured, match=missing):
            self.ready()

    def test_production_refuses_to_start_with_an_unknown_provider(self, sumup: Any) -> None:
        sumup.DEBUG = False
        sumup.PAYMENT_PROVIDER = "fake"

        with pytest.raises(ImproperlyConfigured, match="PAYMENT_PROVIDER"):
            self.ready()

    def test_development_starts_without_a_sumup_account(self, sumup: Any) -> None:
        sumup.DEBUG = True
        sumup.SUMUP_API_KEY = ""

        self.ready()

    def test_production_starts_with_a_complete_sumup_account(self, sumup: Any) -> None:
        sumup.DEBUG = False

        self.ready()
