from django.db import models
from django.db.models import Q

from .identified_model import IdentifiedModel
from .locker_slot import LockerSlot
from .pupil import Pupil
from .school_year import SchoolYear


class Hold(IdentifiedModel):
    class Status(models.TextChoices):
        ACTIVE = "active"
        RELEASED = "released"
        EXPIRED = "expired"
        CONSUMED = "consumed"

    slot = models.ForeignKey(LockerSlot, on_delete=models.PROTECT)
    pupil = models.ForeignKey(Pupil, on_delete=models.PROTECT)
    school_year = models.ForeignKey(SchoolYear, on_delete=models.PROTECT)
    # The pupil's class when the hold was taken; later class changes must not rewrite it.
    class_label = models.CharField(max_length=30)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["slot"], condition=Q(status="active"), name="one_active_hold_per_slot"),
            models.UniqueConstraint(fields=["pupil", "school_year"], condition=Q(status="active"), name="one_active_hold_per_pupil_and_year"),
        ]
