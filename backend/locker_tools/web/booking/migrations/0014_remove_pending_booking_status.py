from django.apps.registry import Apps
from django.db import migrations, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor


def delete_unpaid_bookings(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    # Pending rows were never paid; a booking now exists only after a verified payment.
    # Their tickets and credentials protect them from deletion, so they go first.
    unpaid = apps.get_model("booking", "Booking").objects.filter(status="pending")
    apps.get_model("booking", "SupportTicket").objects.filter(booking__in=unpaid).delete()
    apps.get_model("booking", "AccessCredential").objects.filter(booking__in=unpaid).delete()
    unpaid.delete()


class Migration(migrations.Migration):

    dependencies = [
        ("booking", "0013_one_open_payment_attempt_per_hold"),
    ]

    operations = [
        migrations.RunPython(delete_unpaid_bookings, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="booking",
            name="status",
            field=models.CharField(
                choices=[("confirmed", "Confirmed"), ("cancelled", "Cancelled"), ("revoked", "Revoked")],
                max_length=12,
            ),
        ),
    ]
