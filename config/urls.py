from django.urls import path

from game import academy, puzzles, social, studies, tournaments, views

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
    path("api/room/<uuid:code>/pgn", studies.export_room),
    path("api/studies", studies.studies),
    path("api/studies/<uuid:code>", studies.study),
    path("api/studies/<uuid:code>/pgn", studies.export_study),
    path("api/studies/<uuid:code>/move", studies.branch),
    path("api/studies/<uuid:code>/analyse", studies.analyse),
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
    path("api/puzzles", puzzles.listing),
    path("api/puzzles/<slug:key>", puzzles.puzzle),
    path("api/puzzles/<slug:key>/move", puzzles.solve),
    path("api/lessons", academy.lessons),
    path("api/lessons/<slug:key>/move", academy.lesson_move),
]
