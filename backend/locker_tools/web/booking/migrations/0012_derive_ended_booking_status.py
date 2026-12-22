from collections import defaultdict
from typing import Any

from django.apps.registry import Apps
from django.db import migrations, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor

CONFIRMED_UNIQUE_FIELDS = {
    "one_confirmed_booking_per_slot": ("slot_id",),
    "one_confirmed_booking_per_pupil_and_year": ("pupil_id", "school_year_id"),
}


def ended_bookings_are_confirmed(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    booking = apps.get_model("booking", "Booking")
    rows = list(booking.objects.filter(status__in=["ended", "confirmed"]).order_by("pk"))
    conflicts: list[str] = []
    for constraint, fields in CONFIRMED_UNIQUE_FIELDS.items():
        groups: defaultdict[tuple[Any, ...], list[Any]] = defaultdict(list)
        for row in rows:
            groups[tuple(getattr(row, field) for field in fields)].append(row)
        for group in groups.values():
            if len(group) > 1 and any(row.status == "ended" for row in group):
                ids = ", ".join(f"{row.pk} ({row.status})" for row in group)
                conflicts.append(f"{constraint}: bookings {ids}")
    if conflicts:
        raise RuntimeError(
            "Cannot convert ended bookings to confirmed without violating unique constraints:\n"
            + "\n".join(conflicts)
            + "\nStaff must resolve these bookings manually, then rerun the migration."
        )
    booking.objects.filter(status="ended").update(status="confirmed")


class Migration(migrations.Migration):

    dependencies = [
        ("booking", "0011_locker_unique_nonempty_vendor_lock_id"),
    ]

    operations = [
        migrations.RunPython(ended_bookings_are_confirmed, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="booking",
            name="status",
            field=models.CharField(
                choices=[
                    ("pending", "Pending"),
                    ("confirmed", "Confirmed"),
                    ("cancelled", "Cancelled"),
                    ("revoked", "Revoked"),
                ],
                default="pending",
                max_length=12,
            ),
        ),
    ]
