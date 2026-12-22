from django.apps.registry import Apps
from django.db import migrations, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor


def ended_bookings_are_confirmed(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    booking = apps.get_model("booking", "Booking")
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
