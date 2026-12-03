from django.db import migrations, models


MILK_TYPES = ("breast milk", "formula", "fortified breast milk")


def set_existing_milk_units(apps, schema_editor):
    Feeding = apps.get_model("core", "Feeding")
    Feeding.objects.filter(
        amount__isnull=False,
        method="bottle",
        type__in=MILK_TYPES,
    ).update(amount_unit="ml")


def clear_migrated_milk_units(apps, schema_editor):
    Feeding = apps.get_model("core", "Feeding")
    Feeding.objects.filter(
        amount__isnull=False,
        amount_unit="ml",
        method="bottle",
        type__in=MILK_TYPES,
    ).update(amount_unit=None)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0039_solid_food_allergens_and_supplements"),
    ]

    operations = [
        migrations.AddField(
            model_name="feeding",
            name="amount_unit",
            field=models.CharField(
                blank=True,
                choices=[("ml", "Milliliters")],
                max_length=8,
                null=True,
                verbose_name="Amount unit",
            ),
        ),
        migrations.RunPython(
            set_existing_milk_units,
            reverse_code=clear_migrated_milk_units,
        ),
    ]
