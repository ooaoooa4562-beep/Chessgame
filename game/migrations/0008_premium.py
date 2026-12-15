import uuid
from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("game", "0007_game_results")]
    operations = [
        migrations.CreateModel(name="PremiumOrder", fields=[
            ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
            ("player", models.CharField(max_length=80, db_index=True)),
            ("days", models.PositiveSmallIntegerField()),
            ("stars", models.PositiveIntegerField()),
            ("created", models.DateTimeField(auto_now_add=True)),
            ("paid_at", models.DateTimeField(null=True, blank=True)),
            ("charge", models.CharField(max_length=255, null=True, blank=True, unique=True)),
            ("refunded_at", models.DateTimeField(null=True, blank=True)),
            ("checkout_id", models.CharField(max_length=255, blank=True, default="")),
        ])
    ]
