# Generated for the custom Baby Buddy dashboard.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("babybuddy", "0036_settings_theme")]

    operations = [
        migrations.AddField(
            model_name="settings",
            name="quick_actions",
            field=models.JSONField(blank=True, default=list, help_text="Personal shortcuts shown on a child's dashboard.", verbose_name="Quick actions"),
        ),
    ]
