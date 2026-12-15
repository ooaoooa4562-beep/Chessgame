from django.db import migrations
from django.utils import timezone

def retire(apps, schema_editor):
    Room=apps.get_model("game","Room")
    Room.objects.filter(auto_allowed=True).update(auto_allowed=False)
    Room.objects.filter(grandmaster=True, result="").update(
        result="aborted", ending="mode_retired", finished_at=timezone.now(),
        rating_done=True, assisted=True, coach_allowed=False, auto_allowed=False,
    )

class Migration(migrations.Migration):
    dependencies=[("game","0011_grandmaster")]
    operations=[migrations.RunPython(retire,migrations.RunPython.noop)]
