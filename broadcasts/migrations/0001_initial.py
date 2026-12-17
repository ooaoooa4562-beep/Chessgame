import uuid
import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(name="Subscriber", fields=[
            ("chat_id", models.BigIntegerField(primary_key=True, serialize=False)),
            ("enabled", models.BooleanField(default=True)),
            ("created", models.DateTimeField(auto_now_add=True)),
        ]),
        migrations.CreateModel(name="Campaign", fields=[
            ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
            ("owner", models.BigIntegerField()),
            ("status", models.CharField(db_index=True, default="awaiting", max_length=16)),
            ("payload", models.JSONField(default=dict)),
            ("created", models.DateTimeField(auto_now_add=True)),
            ("source_key", models.CharField(max_length=80, unique=True)),
            ("content_key", models.CharField(max_length=80, null=True, unique=True)),
        ]),
        migrations.CreateModel(name="Delivery", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("status", models.CharField(default="pending", max_length=16)),
            ("updated", models.DateTimeField(default=django.utils.timezone.now)),
            ("campaign", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="broadcasts.campaign")),
            ("subscriber", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="broadcasts.subscriber")),
        ], options={
            "constraints": [models.UniqueConstraint(fields=("campaign", "subscriber"), name="broadcast_once")],
            "indexes": [models.Index(fields=["status", "id"], name="broadcast_queue_idx")],
        }),
        migrations.CreateModel(name="WorkerState", fields=[
            ("id", models.PositiveSmallIntegerField(default=1, primary_key=True, serialize=False)),
            ("next_at", models.DateTimeField(default=django.utils.timezone.now)),
        ]),
    ]
