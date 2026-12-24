from django.db import models

from .identified_model import IdentifiedModel
from .locker import Locker


class LockerCodeChangeStatus(IdentifiedModel):
    """How the latest change of a locker's code went; absent until Spind first changes it. The code is never stored."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        READY = "ready", "Ready"
        ERROR = "error", "Error"

    locker = models.OneToOneField(Locker, on_delete=models.PROTECT, related_name="code_change_status")
    status = models.CharField(max_length=20, choices=Status.choices)
    started_at = models.DateTimeField()
    # Staff-only explanation of an error; written by Spind, never copied from a code system.
    error_message = models.TextField(blank=True)
