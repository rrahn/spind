from django.db import models
from django.db.models import Exists, OuterRef, Q, QuerySet

from .hold import Hold
from .identified_model import IdentifiedModel

# Until resolved, an open attempt may still be paid, so its hold keeps the locker past the deadline.
OPEN_PAYMENT_STATUSES = ("created", "pending", "unknown")


class PaymentAttempt(IdentifiedModel):
    class Status(models.TextChoices):
        CREATED = "created"
        PENDING = "pending"
        SUCCEEDED = "succeeded"
        FAILED = "failed"
        UNKNOWN = "unknown"

    hold = models.ForeignKey(Hold, on_delete=models.PROTECT)
    provider = models.CharField(max_length=30)
    provider_reference = models.CharField(max_length=100, unique=True, null=True, blank=True)
    checkout_url = models.URLField(max_length=500, blank=True, default="")
    amount_cents = models.PositiveIntegerField()
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.CREATED)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["hold"], condition=Q(status__in=OPEN_PAYMENT_STATUSES),
                name="one_open_payment_attempt_per_hold",
            ),
        ]


def open_attempts() -> QuerySet[PaymentAttempt]:
    return PaymentAttempt.objects.filter(status__in=OPEN_PAYMENT_STATUSES)


def hold_has_open_attempt() -> Exists:
    """Condition for Hold querysets: the hold has an attempt whose payment is not resolved yet."""
    return Exists(open_attempts().filter(hold=OuterRef("pk")))
