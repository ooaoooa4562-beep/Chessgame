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
        self.peers = set()
        self.group = "room." + str(self.room_id)
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()
        await self.send_json({"type": "changed"})
        await self.channel_layer.group_send(
            self.group,
            {"type": "peer.hello", "player": self.uid, "sender": self.channel_name},
        )

    async def peer_hello(self, event):
        # Only server-generated events can enter this channel. Never expose
        # player identifiers or Channels routing names to the browser.
        if event["player"] == self.uid:
            return
        await self.peer_here(event)
        await self.channel_layer.send(
            event["sender"], {"type": "peer.here", "sender": self.channel_name}
        )

    async def peer_here(self, event):
        first = not self.peers
        self.peers.add(event["sender"])
        if first:
            await self.send_json({"type": "presence", "online": True})

    async def peer_left(self, event):
        if event["sender"] in self.peers:
            self.peers.remove(event["sender"])
            if not self.peers:
                await self.send_json({"type": "presence", "online": False})

    async def disconnect(self, code):
        if hasattr(self, "group"):
            await self.channel_layer.group_discard(self.group, self.channel_name)
            await self.channel_layer.group_send(
                self.group, {"type": "peer.left", "sender": self.channel_name}
            )

    async def audience_changed(self, event):
        await self.send_json({"type": "audience", "joined": event["joined"]})

    async def room_changed(self, event):
        await self.send_json({"type": "changed"})

    async def receive_json(self, content, **kwargs):
        # Client commands are never accepted on this socket.
        await self.close(code=4400)


@database_sync_to_async
def may_spectate(room_id, uid):
    from .admin_access import blocked, switch_enabled
    from .play_modes import open_rooms
    from .models import Profile

    return bool(
        uid
        and not blocked(uid)
        and switch_enabled("spectator")
        and Profile.objects.filter(pk=uid).exists()
        and open_rooms()
        .filter(pk=room_id, result="")
        .exclude(white=uid)
        .exclude(black=uid)
        .exists()
    )


class AudienceConsumer(AsyncJsonWebsocketConsumer):
    """Publish anonymous entry/exit. Never subscribe a spectator to the private group."""

    group = None

    async def connect(self):
        uid = self.scope["session"].get("player", "")
        code = self.scope["url_route"]["kwargs"]["code"]
        if not await may_spectate(code, uid):
            await self.close(code=4403)
            return
        self.group = "room." + str(code)
        await self.accept()
        await self.channel_layer.group_send(
            self.group, {"type": "audience.changed", "joined": True}
        )

    async def receive(self, text_data=None, bytes_data=None, **kwargs):
        await self.close(code=4400)

    async def disconnect(self, code):
        if self.group:
            await self.channel_layer.group_send(
                self.group, {"type": "audience.changed", "joined": False}
            )
