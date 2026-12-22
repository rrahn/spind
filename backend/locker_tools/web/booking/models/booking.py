from django.db import models
from django.db.models import Q

from .hold import Hold
from .identified_model import IdentifiedModel
from .locker_slot import LockerSlot
from .pupil import Pupil
from .school_year import SchoolYear


class Booking(IdentifiedModel):
    class Status(models.TextChoices):
        PENDING = "pending"
        CONFIRMED = "confirmed"
        CANCELLED = "cancelled"
        REVOKED = "revoked"

    slot = models.ForeignKey(LockerSlot, on_delete=models.PROTECT)
    pupil = models.ForeignKey(Pupil, on_delete=models.PROTECT)
    school_year = models.ForeignKey(SchoolYear, on_delete=models.PROTECT)
    class_label = models.CharField(max_length=30)
    hold = models.OneToOneField(Hold, on_delete=models.PROTECT)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    amount_cents = models.PositiveIntegerField()
    currency = models.CharField(max_length=3)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["slot"], condition=Q(status="confirmed"), name="one_confirmed_booking_per_slot"),
            models.UniqueConstraint(fields=["pupil", "school_year"], condition=Q(status="confirmed"), name="one_confirmed_booking_per_pupil_and_year"),
        ]
