from django.db import migrations, models


def restore(apps, schema_editor):
    Subscriber = apps.get_model("broadcasts", "Subscriber")
    Profile = apps.get_model("game", "Profile")
    Delivery = apps.get_model("broadcasts", "Delivery")
    batch = []
    for player, name in (
        Profile.objects.filter(player__startswith="tg:")
        .values_list("pk", "name")
        .iterator(chunk_size=500)
    ):
        raw = player[3:]
        if (
            raw.isascii()
            and raw.isdecimal()
            and len(raw) <= 19
            and 0 < int(raw) < 2**63
        ):
            batch.append(Subscriber(chat_id=int(raw), name=name))
        if len(batch) == 500:
            Subscriber.objects.bulk_create(batch, ignore_conflicts=True)
            batch = []
    Subscriber.objects.bulk_create(batch, ignore_conflicts=True)
    # Historical opt-outs have no reliable source or timestamp. Never invent either.
    profile = Profile.objects.filter(
        pk=models.functions.Concat(
            models.Value("tg:"),
            models.functions.Cast(models.OuterRef("chat_id"), models.CharField()),
        )
    )
    Subscriber.objects.filter(name="").update(
        name=models.functions.Coalesce(
            models.Subquery(profile.values("name")[:1]), models.Value("")
        )
    )
    rows = Delivery.objects.filter(
        subscriber_id=models.OuterRef("chat_id"),
        campaign__kind="publish",
        status__in=["sent", "failed", "unknown", "deleted"],
    ).order_by("-updated", "-pk")
    Subscriber.objects.filter(last_status="").update(
        last_status=models.functions.Coalesce(
            models.Subquery(rows.values("status")[:1]), models.Value("")
        ),
        last_error=models.functions.Coalesce(
            models.Subquery(rows.values("failure")[:1]), models.Value("")
        ),
        last_sent=models.Subquery(rows.filter(status="sent").values("updated")[:1]),
    )
    Subscriber.objects.filter(
        models.Q(last_sent__isnull=False)
        | models.Q(enabled=False)
        | models.Q(last_status="deleted")
        | models.Q(last_error="blocked")
    ).update(bot_seen=True)
    Subscriber.objects.filter(
        last_status="failed", last_error="blocked", membership_at=None
    ).update(blocked=True)


class Migration(migrations.Migration):
    dependencies = [
        ("broadcasts", "0005_notifications"),
        ("game", "0012_retire_grandmaster"),
    ]
    operations = [migrations.RunPython(restore, migrations.RunPython.noop)]
