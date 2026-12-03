# Generated for the custom Baby Buddy dashboard.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("babybuddy", "0037_settings_quick_actions")]

    operations = [
        migrations.AddField(
            model_name="settings",
            name="dashboard_cards",
            field=models.JSONField(blank=True, default=list, help_text="Personal card layout shown on a child's dashboard.", verbose_name="Dashboard cards"),
        ),
    ]
