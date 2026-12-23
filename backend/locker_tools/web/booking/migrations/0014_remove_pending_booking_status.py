from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("booking", "0013_one_open_payment_attempt_per_hold"),
    ]

    operations = [
        migrations.AlterField(
            model_name="booking",
            name="status",
            field=models.CharField(
                choices=[("confirmed", "Confirmed"), ("cancelled", "Cancelled"), ("revoked", "Revoked")],
                max_length=12,
            ),
        ),
    ]
