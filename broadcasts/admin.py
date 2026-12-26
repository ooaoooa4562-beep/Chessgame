"""Read-only, paginated owner reports. Do not expose stored Telegram payloads."""

from django.db.models import CharField, Count, F, Q, Sum
from django.db.models.functions import Cast
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET

from game.admin_panel import owner_only

from .models import Campaign, Subscriber
from .service import title

PAGE = 20


def page(request, qs):
    try:
        start = max(0, min(100000000, int(request.GET.get("offset", 0))))
    except ValueError:
        start = 0
    return qs[start : start + PAGE], {
        "offset": start,
        "limit": PAGE,
        "total": qs.count(),
    }


def identity(row):
    return {"id": str(row.pk), "name": row.name, "username": row.username}


@owner_only
@require_GET
def users(request):
    all_users = Subscriber.objects.all()
    filters = {
        "bot": Q(bot_seen=True),
        "subscribed": Q(enabled=True),
        "active": Q(enabled=True, blocked=False),
        "off": Q(enabled=False),
        "command": Q(events__kind="unsubscribe"),
        "blocked": Q(blocked=True),
        "failed": Q(last_status="failed"),
        "pending": Q(last_status="pending"),
        "unknown": Q(last_status="unknown"),
    }
    counts = all_users.aggregate(
        all=Count("pk"),
        **{
            key: Count("pk", filter=value)
            for key, value in filters.items()
            if key != "command"
        },
    )
    counts["command"] = all_users.filter(filters["command"]).distinct().count()
    qs = all_users.filter(filters.get(request.GET.get("filter"), Q()))
    if request.GET.get("filter") == "command":
        qs = qs.distinct()
    term = request.GET.get("q", "").strip().lstrip("@")[:100]
    if term:
        qs = qs.annotate(tid=Cast("chat_id", CharField())).filter(
            Q(tid__icontains=term)
            | Q(name__icontains=term)
            | Q(username__icontains=term)
        )
    sorts = {
        "name": ["name"],
        "status": ["-blocked", "enabled", "last_status"],
        "off": [F("unsubscribed_at").desc(nulls_last=True)],
        "sent": [F("last_sent").desc(nulls_last=True)],
        "new": ["-created"],
    }
    rows, meta = page(
        request, qs.order_by(*sorts.get(request.GET.get("sort"), ["-created"]), "pk")
    )
    return JsonResponse(
        {
            **meta,
            "counts": counts,
            "items": [
                {
                    **identity(r),
                    "enabled": r.enabled,
                    "blocked": r.blocked,
                    "off": r.unsubscribed_at,
                    "sent": r.last_sent,
                    "status": r.last_status,
                    "reason": r.last_error,
                }
                for r in rows
            ],
        }
    )


@owner_only
@require_GET
def history(request, uid):
    if uid >= 2**63:
        return JsonResponse({"error": "Invalid ID"}, status=400)
    row = get_object_or_404(Subscriber, pk=uid)
    events, meta = page(request, row.events.order_by("-at", "-pk"))
    return JsonResponse(
        {**meta, "user": identity(row), "items": list(events.values("kind", "at"))}
    )


def summary(c):
    return {
        "id": c.pk,
        "label": title(c),
        "created": c.created,
        "kind": c.kind,
        "status": c.status,
        "target": c.target_id,
    }


@owner_only
@require_GET
def campaigns(request):
    qs = Campaign.objects.annotate(
        total=Count("delivery"),
        sent=Count("delivery", filter=Q(delivery__status__in=["sent", "deleted"])),
    )
    rows, meta = page(request, qs.order_by("-created", "pk"))
    return JsonResponse(
        {
            **meta,
            "items": [{**summary(c), "sent": c.sent, "total": c.total} for c in rows],
        }
    )


@owner_only
@require_GET
def details(request, code):
    c = get_object_or_404(Campaign, pk=code)
    qs = c.delivery_set.all()
    groups = list(
        qs.values("status", "failure")
        .annotate(n=Count("pk"), attempts=Sum("attempts"))
        .order_by("status", "failure")
    )
    if request.GET.get("filter"):
        qs = qs.filter(status=request.GET["filter"][:16])
    rows, meta = page(
        request, qs.select_related("subscriber").order_by("-updated", "pk")
    )
    return JsonResponse(
        {
            **meta,
            "campaign": summary(c),
            "groups": groups,
            "items": [
                {
                    **identity(d.subscriber),
                    "status": d.status,
                    "reason": d.failure,
                    "at": d.updated,
                    "attempts": d.attempts,
                    "message_id": d.message_id,
                }
                for d in rows
            ],
        }
    )
