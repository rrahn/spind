import logging
from collections import Counter
from typing import Any

from django.core.management.base import BaseCommand

from ...models.payment_attempt import open_attempts
from ...payments import ProviderUnavailable, payment_provider, withdraw_attempt
from ...services import database_now

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Settle open payment attempts whose hold deadline has passed: withdraw each checkout, book the paid ones "
        "and close the rest. Meant to run every few minutes; an unanswered attempt is retried on the next run."
    )

    def handle(self, *args: Any, **options: Any) -> None:
        provider = payment_provider()
        outcomes: Counter[str] = Counter()
        overdue = open_attempts().filter(hold__expires_at__lte=database_now()).order_by("created_at")
        for attempt in overdue:
            try:
                outcomes[withdraw_attempt(attempt, provider).outcome] += 1
            except ProviderUnavailable:
                logger.warning("Payment attempt %s could not be reconciled: the provider gave no answer.", attempt.pk)
                outcomes["unanswered"] += 1
        self.stdout.write(
            f"Checked {outcomes.total()} overdue payment attempts: {outcomes['booked']} booked, "
            f"{outcomes['closed']} closed, {outcomes['pending'] + outcomes['failed']} still open, "
            f"{outcomes['unanswered']} unanswered."
        )
