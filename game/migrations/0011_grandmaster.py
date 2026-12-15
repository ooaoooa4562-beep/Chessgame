from django.db import migrations, models
class Migration(migrations.Migration):
    dependencies=[("game","0010_friend_autoplay")]
    operations=[migrations.AddField(model_name="room",name="grandmaster",field=models.BooleanField(default=False,db_default=False))]
