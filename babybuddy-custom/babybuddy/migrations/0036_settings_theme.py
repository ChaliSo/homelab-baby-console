# Generated for the custom Baby Buddy interface.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("babybuddy", "0035_alter_settings_language"),
    ]

    operations = [
        migrations.AddField(
            model_name="settings",
            name="theme",
            field=models.CharField(
                choices=[
                    ("classic", "Baby Buddy classic"),
                    ("calm", "Calm"),
                    ("system", "Follow system"),
                    ("night", "Night"),
                ],
                default="classic",
                help_text="Choose a bundled theme or follow your device setting.",
                max_length=16,
                verbose_name="Appearance",
            ),
        ),
    ]
