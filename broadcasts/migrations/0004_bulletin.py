import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("broadcasts", "0003_campaign_report_pending_delivery_failure")]

    operations = [
        migrations.CreateModel(
            name="Bulletin",
            fields=[
                ("campaign", models.OneToOneField(
                    on_delete=django.db.models.deletion.CASCADE,
                    primary_key=True, serialize=False, to="broadcasts.campaign",
                )),
                ("body", models.TextField()),
                ("updated", models.DateTimeField(db_index=True, default=django.utils.timezone.now)),
            ],
        ),
    ]
