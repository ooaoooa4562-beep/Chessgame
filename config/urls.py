from django.urls import path

from game import social, tournaments, views

urlpatterns = [
    path("", views.home),
    path("health", views.health),
    path("api/auth", views.auth),
    path("api/new", views.new),
    path("api/join", views.join),
    path("api/room/<uuid:code>", views.room),
    path("api/room/<uuid:code>/report", views.report),
    *[
        path("api/room/<uuid:code>/" + kind, views.action, {"kind": kind})
        for kind in ("move", "resign", "draw", "rematch", "cancel", "bot")
    ],
    path("api/history", views.history),
    path("api/live", views.live),
    path("api/profile", social.profile),
    path("api/friends", social.friends),
    path("api/friends/request", social.friend_request),
    path("api/friends/<int:pk>", social.friend_profile),
    path("api/friends/<int:pk>/action", social.friend_action),
    path("api/block", social.block),
    path("api/notifications", social.notifications),
    path("api/leaders", social.leaders),
    path("api/tournaments", tournaments.tournaments),
    path("api/tournaments/<uuid:code>", tournaments.tournament),
    path("api/lessons", social.lessons),
    path("api/lessons/<slug:key>/move", social.lesson_move),
]
