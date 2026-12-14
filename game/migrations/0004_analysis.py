from django.db import migrations, models
import django.db.models.deletion
class Migration(migrations.Migration):
    dependencies=[("game","0003_competition")]
    operations=[migrations.CreateModel(name="MoveAnalysis",fields=[
        ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
        ("ply",models.PositiveIntegerField()),("data",models.JSONField(default=dict)),("created",models.DateTimeField(auto_now_add=True)),
        ("room",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to="game.room"))],
        options={"constraints":[models.UniqueConstraint(fields=("room","ply"),name="unique_move_analysis")]})]
