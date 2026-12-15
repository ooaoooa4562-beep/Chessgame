"""WebSocket is a notification channel; HTTP remains authoritative."""

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from channels.db import database_sync_to_async
from django.db import transaction
from .models import Room


def notify(room_id):
    def publish():
        try:
            layer = get_channel_layer()
            if layer:
                async_to_sync(layer.group_send)(
                    "room." + str(room_id), {"type": "room.changed"}
                )
        except Exception:
            # A channel layer outage must not undo a committed move.
            import logging

            logging.getLogger(__name__).exception("Room notification failed")

    transaction.on_commit(publish)


@database_sync_to_async
def authorized(room_id, uid):
    from django.db.models import Q
    from .admin_access import blocked

    return bool(
        uid
        and not blocked(uid)
        and Room.objects.filter(Q(white=uid) | Q(black=uid), pk=room_id).exists()
    )


class RoomConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        self.uid = self.scope["session"].get("player", "")
        self.room_id = self.scope["url_route"]["kwargs"]["code"]
        if not await authorized(self.room_id, self.uid):
            await self.close(code=4403)
            return
        self.group = "room." + str(self.room_id)
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()
        await self.send_json({"type": "changed"})

    async def disconnect(self, code):
        if hasattr(self, "group"):
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def room_changed(self, event):
        await self.send_json({"type": "changed"})

    async def receive_json(self, content, **kwargs):
        # Client commands are never accepted on this socket.
        await self.close(code=4400)
