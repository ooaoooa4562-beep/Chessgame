import uuid
from django.db import migrations, models
import django.db.models.deletion
class Migration(migrations.Migration):
    dependencies=[("game","0004_analysis")]
    operations=[
        migrations.AddField(model_name="room",name="watch_white",field=models.BooleanField(default=False)),
        migrations.AddField(model_name="room",name="watch_black",field=models.BooleanField(default=False)),
        migrations.CreateModel(name="PuzzleRun",fields=[
          ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
          ("mode",models.CharField(max_length=12)),("order",models.JSONField(default=list)),("cursor",models.PositiveIntegerField(default=0)),
          ("score",models.PositiveIntegerField(default=0)),("mistakes",models.PositiveSmallIntegerField(default=0)),
          ("started",models.DateTimeField(auto_now_add=True)),("deadline",models.DateTimeField(null=True)),
          ("finished",models.DateTimeField(null=True)),("duration",models.PositiveSmallIntegerField(default=0)),
          ("profile",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to="game.profile"))]),
        migrations.CreateModel(name="LeagueWeek",fields=[
          ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
          ("week",models.DateField()),("tier",models.PositiveSmallIntegerField(default=0)),("points",models.PositiveIntegerField(default=0)),
          ("profile",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to="game.profile"))],
          options={"constraints":[models.UniqueConstraint(fields=("profile","week"),name="unique_league_week")],
                   "indexes":[models.Index(fields=["week","tier","-points"],name="league_standings_idx")]}),
    ]
