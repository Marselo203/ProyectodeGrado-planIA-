from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("plans", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="project",
            name="floors",
            field=models.IntegerField(default=1),
        ),
    ]
