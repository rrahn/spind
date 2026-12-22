from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("booking", "0009_remove_placement"),
    ]

    operations = [
        migrations.AddField(
            model_name="classroom",
            name="map_x",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="classroom",
            name="map_y",
            field=models.PositiveIntegerField(default=0),
        ),
    ]
