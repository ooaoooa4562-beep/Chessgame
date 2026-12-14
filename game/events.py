"""Only send committed invalidations. A reconnect always reads current database state."""

import hashlib
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction

logger = logging.getLogger(__name__)


def user_group(uid):
    return "user." + hashlib.sha256(uid.encode()).hexdigest()


def game_group(code):
    return "game." + str(code)


def publish(group, event):
    try:
        async_to_sync(get_channel_layer().group_send)(group, event)
    except Exception:
        # The transaction has committed. Never tell the client to repeat a successful move.
        logger.warning("Channel layer unavailable, HTTP recovery active", exc_info=True)


def tell(uid, kind, **data):
    if uid and uid != "engine":
        transaction.on_commit(
            lambda: publish(
                user_group(uid),
                {
                    "type": "notice",
                    "kind": kind,
                    **data,
                },
            )
        )


def changed(room):
    group, revision = game_group(room.pk), room.revision
    transaction.on_commit(lambda: publish(group, {"type": "updated", "revision": revision}))


def wake(job):
    """Advisory hints for the worker. The indexed DB deadlines remain authoritative."""
    from time import time_ns

    from .security import cached

    transaction.on_commit(lambda: cached("set", "wake:" + job, str(time_ns()), timeout=600))
