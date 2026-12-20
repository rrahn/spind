import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Q

CLAIMS = ("hold", "booking")


class Migration(migrations.Migration):

    dependencies = [
        ("booking", "0006_claims_keep_pupil_class"),
    ]

    operations = [
        migrations.RemoveConstraint(model_name="hold", name="one_active_hold_per_placement"),
        migrations.RemoveConstraint(model_name="booking", name="one_confirmed_booking_per_placement"),
        migrations.RemoveField(model_name="hold", name="placement"),
        migrations.RemoveField(model_name="booking", name="placement"),
        *[
            operation
            for name in CLAIMS
            for operation in (
                migrations.AlterField(
                    model_name=name, name="pupil",
                    field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="booking.pupil"),
                ),
                migrations.AlterField(
                    model_name=name, name="school_year",
                    field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="booking.schoolyear"),
                ),
                migrations.AlterField(model_name=name, name="class_label", field=models.CharField(max_length=30)),
            )
        ],
        migrations.AddConstraint(
            model_name="hold",
            constraint=models.UniqueConstraint(
                condition=Q(status="active"), fields=("pupil", "school_year"), name="one_active_hold_per_pupil_and_year",
            ),
        ),
        migrations.AddConstraint(
            model_name="booking",
            constraint=models.UniqueConstraint(
                condition=Q(status="confirmed"), fields=("pupil", "school_year"), name="one_confirmed_booking_per_pupil_and_year",
            ),
        ),
    ]
