import os

from channels.routing import ProtocolTypeRouter, URLRouter
from channels.sessions import SessionMiddlewareStack
from django.core.asgi import get_asgi_application
from django.urls import path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
http = get_asgi_application()

from game.consumers import ChessSocket, SameOrigin  # noqa: E402

application = ProtocolTypeRouter(
    {
        "http": http,
        "websocket": SameOrigin(
            SessionMiddlewareStack(
                URLRouter(
                    [
                        path("ws/lobby/", ChessSocket.as_asgi()),
                        path("ws/room/<uuid:code>/", ChessSocket.as_asgi()),
                    ]
                )
            )
        ),
    }
)
