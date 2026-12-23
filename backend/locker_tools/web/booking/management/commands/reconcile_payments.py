import logging
from collections import Counter
from typing import Any

from django.core.management.base import BaseCommand

from ...models.payment_attempt import open_attempts
from ...payments import ProviderUnavailable, check_attempt, payment_provider

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    """Settle every open payment attempt the way the guardian's own check would.

    The backup for guardians who never come back from SumUp: a paid payment is booked, an expired one frees its
    locker, and an attempt whose payment link was never handed out closes after its hold deadline. Run every
    minute; an attempt SumUp does not answer for is retried on the next run.
    """

    help = "Book paid and close ended payment attempts nobody checked; meant to run every minute."

    def handle(self, *args: Any, **options: Any) -> None:
        outcomes: Counter[str] = Counter()
        for attempt in open_attempts().order_by("created_at"):
            try:
                outcomes[check_attempt(attempt, payment_provider).outcome] += 1
            except ProviderUnavailable:
                logger.warning("Payment attempt %s could not be reconciled: the provider gave no answer.", attempt.pk)
                outcomes["unanswered"] += 1
        self.stdout.write(
            f"Checked {outcomes.total()} open payment attempts: {outcomes['booked']} booked, "
            f"{outcomes['closed']} closed, {outcomes['pending'] + outcomes['failed']} still open, "
            f"{outcomes['unanswered']} unanswered."
        )
