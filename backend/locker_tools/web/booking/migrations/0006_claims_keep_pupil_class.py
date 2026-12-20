import django.db.models.deletion
from django.db import migrations, models

CLAIMS = ("hold", "booking")


def backfill_claims(apps, schema_editor):
    """Copy pupil, school year and class label from each hold's and booking's own placement."""
    for name in CLAIMS:
        model = apps.get_model("booking", name)
        for claim in model.objects.select_related("placement__class_group"):
            placement = claim.placement
            model.objects.filter(pk=claim.pk).update(
                pupil_id=placement.pupil_id,
                school_year_id=placement.school_year_id,
                class_label=placement.class_group.label,
            )


def nullable_fields():
    return (
        ("pupil", models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, to="booking.pupil")),
        ("school_year", models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, to="booking.schoolyear")),
        ("class_label", models.CharField(max_length=30, null=True)),
    )


class Migration(migrations.Migration):

    dependencies = [
        ("booking", "0005_pupil_current_class"),
    ]

    operations = [
        *[
            migrations.AddField(model_name=name, name=field, field=definition)
            for name in CLAIMS for field, definition in nullable_fields()
        ],
        migrations.RunPython(backfill_claims, migrations.RunPython.noop),
    ]
