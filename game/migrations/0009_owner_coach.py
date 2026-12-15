from django.db import migrations, models
class Migration(migrations.Migration):
    dependencies=[("game","0008_premium")]
    operations=[migrations.AddField(model_name="room",name="coach_allowed",field=models.BooleanField(default=False,db_default=False))]
