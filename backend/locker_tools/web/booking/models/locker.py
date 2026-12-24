from django.db import models
from django.db.models import Q

from .identified_model import IdentifiedModel
from .locker_unit import LockerUnit


class Locker(IdentifiedModel):
    class CodeStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        READY = "ready", "Ready"
        ERROR = "error", "Error"

    unit = models.ForeignKey(LockerUnit, on_delete=models.PROTECT)
    compartment = models.PositiveIntegerField()
    serviceable = models.BooleanField(default=True)
    code_system = models.CharField(max_length=100, blank=True)
    lock_ref = models.CharField(max_length=100, blank=True)
    # Whether the lock's current code can be trusted; empty until Spind first issues one. The code is never stored.
    code_status = models.CharField(max_length=20, choices=CodeStatus.choices, blank=True)
    # Staff-only explanation of an error; written by Spind, never copied from a code system.
    code_error = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["unit", "compartment"], name="locker_compartment_unique"),
            models.UniqueConstraint(
                fields=["lock_ref"],
                condition=~Q(lock_ref=""),
                name="unique_nonempty_lock_ref",
            ),
        ]
