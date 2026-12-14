import uuid
from django.db import migrations, models
class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [migrations.CreateModel(name="Room", fields=[
      ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
      ("white", models.CharField(max_length=80)), ("black", models.CharField(blank=True,max_length=80)),
      ("white_name", models.CharField(max_length=100)), ("black_name", models.CharField(blank=True,max_length=100)),
      ("mode", models.CharField(default="friend",max_length=12)), ("level", models.PositiveSmallIntegerField(default=3)),
      ("moves", models.JSONField(default=list)), ("seconds", models.PositiveIntegerField(default=300)),
      ("white_ms", models.BigIntegerField(default=300000)), ("black_ms", models.BigIntegerField(default=300000)),
      ("started", models.DateTimeField(null=True)), ("result", models.CharField(blank=True,max_length=40)),
      ("created", models.DateTimeField(auto_now_add=True)),
    ])]
