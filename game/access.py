"""Visibility and blocks are checked for listings, individual snapshots, PGN and live updates."""

from django.db.models import Q

from .api import need
from .models import Block, Friendship, Profile, Room


def participants(uid):
    return Q(white=uid) | Q(black=uid)


def friendship(a, b):
    return Q(sender_id=a, receiver_id=b) | Q(sender_id=b, receiver_id=a)


def friends(uid):
    rows = Friendship.objects.filter(Q(sender_id=uid) | Q(receiver_id=uid), accepted=True)
    return {b if a == uid else a for a, b in rows.values_list("sender_id", "receiver_id")}


def blocks(uid):
    rows = Block.objects.filter(Q(owner_id=uid) | Q(target_id=uid))
    return {b if a == uid else a for a, b in rows.values_list("owner_id", "target_id")}


def blocked(a, b):
    return Block.objects.filter(Q(owner_id=a, target_id=b) | Q(owner_id=b, target_id=a)).exists()


def active_rated(uid):
    return Room.objects.filter(participants(uid), rated=True, result="").exclude(black="").exists()


def allow_view(r, uid, players):
    if uid in (r.white, r.black):
        return
    need(
        r.black
        and r.mode in ("match", "friend", "tournament")
        and len(players) == 2
        and r.result != "*",
        "Нет доступа к партии",
        404,
    )
    need(not blocks(uid).intersection(players), "Нет доступа к партии", 404)
    permitted = friends(uid) if any(p.visibility == "friends" for p in players.values()) else set()
    need(
        all(
            p.visibility == "public" or p.visibility == "friends" and p.pk in permitted
            for p in players.values()
        ),
        "Нет доступа к партии",
        404,
    )


def visible_ids(uid):
    return (
        Profile.objects.filter(
            Q(visibility="public") | Q(visibility="friends", pk__in=friends(uid))
        )
        .exclude(pk__in=blocks(uid))
        .values("pk")
    )
