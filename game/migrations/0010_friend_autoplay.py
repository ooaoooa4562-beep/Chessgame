from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies=[("game","0009_owner_coach")]
    operations=[
        migrations.AddField(model_name="room",name="auto_allowed",field=models.BooleanField(default=False,db_default=False)),
        migrations.AddField(model_name="room",name="assisted",field=models.BooleanField(default=False,db_default=False)),
    ]
