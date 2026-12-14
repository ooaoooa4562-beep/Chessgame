from django.db import migrations, models
import django.db.models.deletion
class Migration(migrations.Migration):
    dependencies=[("game","0002_social")]
    operations=[
        migrations.AddField(model_name="room",name="rated",field=models.BooleanField(default=False)),
        migrations.AddField(model_name="room",name="rating_done",field=models.BooleanField(default=False)),
        migrations.AddField(model_name="room",name="increment",field=models.PositiveSmallIntegerField(default=0)),
        migrations.AddIndex(model_name="room",index=models.Index(fields=["white","-created"],name="room_white_recent")),
        migrations.AddIndex(model_name="room",index=models.Index(fields=["black","-created"],name="room_black_recent")),
        migrations.CreateModel(name="Rating",fields=[
          ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
          ("category",models.CharField(max_length=12)),("value",models.IntegerField(default=800)),("games",models.PositiveIntegerField(default=0)),
          ("profile",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to="game.profile"))],
          options={"constraints":[models.UniqueConstraint(fields=("profile","category"),name="unique_rating_category")],"indexes":[models.Index(fields=["category","-value"],name="rating_rank_idx")]}),
        migrations.CreateModel(name="RatingChange",fields=[
          ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
          ("before",models.IntegerField()),("after",models.IntegerField()),("created",models.DateTimeField(auto_now_add=True)),
          ("rating",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to="game.rating")),("room",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to="game.room"))],
          options={"constraints":[models.UniqueConstraint(fields=("rating","room"),name="unique_rating_change")]}),
        migrations.CreateModel(name="Medal",fields=[
          ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),("key",models.CharField(max_length=40)),("earned",models.DateTimeField(auto_now_add=True)),
          ("profile",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to="game.profile"))],
          options={"constraints":[models.UniqueConstraint(fields=("profile","key"),name="unique_medal")]}),
        migrations.CreateModel(name="PuzzleResult",fields=[
          ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),("puzzle",models.CharField(max_length=30)),("solved",models.DateTimeField(auto_now_add=True)),
          ("profile",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to="game.profile"))],
          options={"constraints":[models.UniqueConstraint(fields=("profile","puzzle"),name="unique_puzzle_result")]}),
    ]
