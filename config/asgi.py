import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
from django.core.asgi import get_asgi_application

django_asgi = get_asgi_application()
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.sessions import SessionMiddlewareStack
from channels.security.websocket import AllowedHostsOriginValidator
from django.urls import path
from game.realtime import AudienceConsumer, RoomConsumer

application = ProtocolTypeRouter(
    {
        "http": django_asgi,
        "websocket": AllowedHostsOriginValidator(
            SessionMiddlewareStack(
                URLRouter(
                    [
                        path("ws/watch/<uuid:code>", AudienceConsumer.as_asgi()),
                        path("ws/room/<uuid:code>", RoomConsumer.as_asgi()),
                    ]
                )
            )
        ),
    }
)
