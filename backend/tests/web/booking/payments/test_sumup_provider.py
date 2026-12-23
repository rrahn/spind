import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sumup.checkouts import CheckoutsResource

from locker_tools.web.booking.payments import (
    PaymentResult,
    PaymentStatus,
    ProviderPayment,
    ProviderUnavailable,
    SumUpPaymentProvider,
)

Handler = Callable[[httpx.Request], httpx.Response]
VALID_UNTIL = datetime(2026, 9, 1, 12, 30, tzinfo=UTC)


def checkout(reference: str = "ref-1", **fields: Any) -> dict[str, Any]:
    """A checkout as SumUp's Checkouts API returns it."""
    return {
        "id": f"sumup-{reference}", "checkout_reference": reference, "amount": 23.5, "currency": "EUR",
        "merchant_code": "MTEST", "status": "PENDING",
        "hosted_checkout_url": f"https://checkout.sumup.com/pay/{reference}", **fields,
    }


class SumUpDouble:
    """Answers each request with the next scripted handler and records what was asked."""

    def __init__(self, *handlers: Handler) -> None:
        self.handlers = list(handlers)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.handlers.pop(0)(request)

    def provider(self) -> SumUpPaymentProvider:
        client = httpx.Client(base_url="https://api.sumup.com", transport=httpx.MockTransport(self))
        return SumUpPaymentProvider(CheckoutsResource(client), merchant_code="MTEST")


def answer(status: int, body: object) -> Handler:
    return lambda request: httpx.Response(status, json=body)


def fail(error: type[httpx.TransportError]) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        raise error("no answer", request=request)
    return handler


def start(provider: SumUpPaymentProvider) -> ProviderPayment:
    return provider.start_payment(
        "ref-1", 2350, "EUR", valid_until=VALID_UNTIL, description="Schließfach 2026/27",
        redirect_url="https://spind.example.invalid/konto",
    )


class TestStartPayment:
    def test_creates_a_hosted_checkout_for_the_reference_in_major_units(self) -> None:
        sumup = SumUpDouble(answer(201, checkout()))

        payment = start(sumup.provider())

        assert payment == ProviderPayment(id="sumup-ref-1", pay_url="https://checkout.sumup.com/pay/ref-1")
        [request] = sumup.requests
        assert (request.method, request.url.path) == ("POST", "/v0.1/checkouts")
        assert json.loads(request.content) == {
            "checkout_reference": "ref-1", "amount": 23.5, "currency": "EUR", "merchant_code": "MTEST",
            "description": "Schließfach 2026/27", "redirect_url": "https://spind.example.invalid/konto",
            "valid_until": VALID_UNTIL.isoformat(), "hosted_checkout": {"enabled": True},
        }

    def test_duplicate_reference_returns_the_checkout_created_before(self) -> None:
        sumup = SumUpDouble(
            answer(409, {"error_code": "DUPLICATED_CHECKOUT", "message": "Checkout with this checkout reference and pay to email already exists"}),
            answer(200, [checkout()]),
        )

        payment = start(sumup.provider())

        assert payment.id == "sumup-ref-1"
        lookup = sumup.requests[1]
        assert (lookup.method, lookup.url.path, dict(lookup.url.params)) == (
            "GET", "/v0.1/checkouts", {"checkout_reference": "ref-1"},
        )

    def test_duplicate_reference_that_cannot_be_found_is_unavailable(self) -> None:
        sumup = SumUpDouble(answer(409, {"error_code": "DUPLICATED_CHECKOUT"}), answer(200, []))

        with pytest.raises(ProviderUnavailable):
            start(sumup.provider())

    @pytest.mark.parametrize("handler", [
        answer(500, {"message": "internal"}),
        answer(429, {"message": "slow down"}),
        answer(401, {"title": "Unauthorized"}),
        fail(httpx.ReadTimeout),
        fail(httpx.ConnectError),
        lambda request: httpx.Response(201, text="<html>maintenance</html>"),
        answer(201, {"id": ["not", "a", "string"]}),
    ], ids=["server-error", "rate-limited", "unauthorized", "timeout", "unreachable", "not-json", "unreadable-checkout"])
    def test_answer_without_a_checkout_is_unavailable(self, handler: Handler) -> None:
        with pytest.raises(ProviderUnavailable):
            start(SumUpDouble(handler).provider())

    def test_checkout_without_a_payment_page_is_unavailable(self) -> None:
        sumup = SumUpDouble(answer(201, checkout(hosted_checkout_url=None)))

        with pytest.raises(ProviderUnavailable):
            start(sumup.provider())


class TestFindPayment:
    def test_finds_the_checkout_by_reference(self) -> None:
        sumup = SumUpDouble(answer(200, [checkout("ref-2")]))

        assert sumup.provider().find_payment("ref-2") == ProviderPayment(
            id="sumup-ref-2", pay_url="https://checkout.sumup.com/pay/ref-2",
        )

    def test_unknown_reference_has_no_payment(self) -> None:
        assert SumUpDouble(answer(200, [])).provider().find_payment("ref-2") is None

    @pytest.mark.parametrize("handler", [fail(httpx.ConnectError), answer(200, {"not": "a list"})], ids=["unreachable", "unreadable"])
    def test_failed_lookup_is_unavailable(self, handler: Handler) -> None:
        with pytest.raises(ProviderUnavailable):
            SumUpDouble(handler).provider().find_payment("ref-2")


class TestPaymentResult:
    @pytest.mark.parametrize(("sumup_status", "status"), [
        ("PENDING", PaymentStatus.OPEN), ("FAILED", PaymentStatus.DECLINED), ("PAID", PaymentStatus.PAID),
        ("EXPIRED", PaymentStatus.CLOSED),
    ])
    def test_reads_the_checkout_by_id_in_minor_units(self, sumup_status: str, status: PaymentStatus) -> None:
        sumup = SumUpDouble(answer(200, checkout(status=sumup_status, amount=20.1)))

        result = sumup.provider().payment_result("sumup-ref-1")

        assert sumup.requests[0].url.path == "/v0.1/checkouts/sumup-ref-1"
        assert result == PaymentResult(id="sumup-ref-1", reference="ref-1", status=status, amount_cents=2010, currency="EUR")

    @pytest.mark.parametrize("handler", [
        fail(httpx.ConnectError),
        answer(404, {"error_code": "NOT_FOUND"}),
        answer(200, checkout(status="UNKNOWN")),
        answer(200, checkout(amount=20.005)),
        answer(200, checkout(checkout_reference=None)),
        answer(200, checkout(status="PAID", merchant_code="MOTHER")),
    ], ids=["unreachable", "not-found", "unknown-status", "fractional-cents", "no-reference", "other-merchant"])
    def test_answer_that_is_no_definite_result_is_unavailable(self, handler: Handler) -> None:
        with pytest.raises(ProviderUnavailable):
            SumUpDouble(handler).provider().payment_result("sumup-ref-1")
