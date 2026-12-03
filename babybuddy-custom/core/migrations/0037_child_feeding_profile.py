# Generated for child-specific dashboard preferences.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0036_medication")]

    operations = [
        migrations.AddField(
            model_name="child",
            name="feeding_profile",
            field=models.CharField(
                choices=[
                    ("breast", "Breastfeeding"),
                    ("formula", "Formula feeding"),
                    ("mixed", "Mixed feeding"),
                ],
                default="mixed",
                help_text="Used to show the feeding and pumping tools relevant to this child.",
                max_length=16,
                verbose_name="Feeding plan",
            ),
        )
    ]
