from django.db import migrations, models
import django.db.models.deletion
class Migration(migrations.Migration):
    dependencies=[("game","0005_play_modes")]
    operations=[
      migrations.CreateModel(name="Moderation",fields=[
        ("profile",models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,primary_key=True,serialize=False,to="game.profile")),
        ("blocked",models.BooleanField(default=False)),("updated",models.DateTimeField(auto_now=True))]),
      migrations.CreateModel(name="AdminAudit",fields=[
        ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
        ("actor",models.CharField(max_length=80)),("action",models.CharField(max_length=80)),("target",models.CharField(max_length=100)),
        ("reason",models.CharField(max_length=300)),("details",models.JSONField(default=dict)),("created",models.DateTimeField(auto_now_add=True))]),
      migrations.CreateModel(name="AdminSwitch",fields=[
        ("key",models.CharField(max_length=40,primary_key=True,serialize=False)),("enabled",models.BooleanField(default=True))])
    ]
