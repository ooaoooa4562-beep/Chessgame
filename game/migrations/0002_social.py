import uuid
from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [("game","0001_initial")]
    operations = [
        migrations.AddField(model_name="room",name="draw_by",field=models.CharField(blank=True,default="",max_length=80),preserve_default=False),
        migrations.AddField(model_name="room",name="rematch_by",field=models.CharField(blank=True,default="",max_length=80),preserve_default=False),
        migrations.AddField(model_name="room",name="rematch_room",field=models.UUIDField(blank=True,null=True)),
        migrations.CreateModel(name="Profile",fields=[
            ("player",models.CharField(max_length=80,primary_key=True,serialize=False)),
            ("code",models.UUIDField(default=uuid.uuid4,editable=False,unique=True)),
            ("name",models.CharField(max_length=100)),("lessons",models.JSONField(default=list)),("created",models.DateTimeField(auto_now_add=True))]),
        migrations.CreateModel(name="Friendship",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("accepted",models.BooleanField(default=False)),("created",models.DateTimeField(auto_now_add=True)),
            ("sender",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="sent_requests",to="game.profile")),
            ("receiver",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="received_requests",to="game.profile"))],
            options={"constraints":[models.UniqueConstraint(fields=("sender","receiver"),name="unique_friend_request")]}),
    ]
