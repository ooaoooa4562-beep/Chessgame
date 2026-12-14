from django.urls import path
from game import views, social, competition, analysis, play_modes, admin_panel
urlpatterns = [
 path("", views.home), path("health", views.health), path("api/auth", views.auth),
 path("api/new", views.new), path("api/join", views.join),
 path("api/room/<uuid:code>", views.room), path("api/room/<uuid:code>/move", views.move),
 path("api/room/<uuid:code>/resign", views.resign), path("api/room/<uuid:code>/claim-draw", views.claim_draw), path("api/history", views.history),
 path("api/profile",social.profile), path("api/friends",social.friends),
 path("api/friends/request",social.friend_request),path("api/friends/<int:pk>",social.friend_profile),
 path("api/friends/<int:pk>/action",social.friend_action),
 path("api/room/<uuid:code>/draw",social.draw),path("api/room/<uuid:code>/rematch",social.rematch),
 path("api/puzzles/<slug:key>/hint",competition.puzzle_hint),
 path("api/admin/auto/start",admin_panel.auto_start),path("api/admin/auto/<uuid:code>/step",admin_panel.auto_step),
 path("api/admin/catalog",admin_panel.catalog),path("api/admin/report/<slug:key>",admin_panel.report),path("api/admin/export/<slug:key>",admin_panel.export_csv),path("api/admin/action/<slug:key>",admin_panel.action),
 path("api/ratings",competition.ratings),path("api/leaders",competition.leaders),
 path("api/puzzles",competition.puzzle_list),path("api/puzzles/<slug:key>/move",competition.puzzle_move),
 path("api/room/<uuid:code>/replay",competition.replay),path("api/active",competition.active),
 path("api/room/<uuid:code>/analysis",analysis.cached),path("api/room/<uuid:code>/analysis/move",analysis.move_analysis),
 path("api/challenges/start",play_modes.start_run),path("api/challenges/records",play_modes.run_records),
 path("api/challenges/<uuid:code>",play_modes.run_status),path("api/challenges/<uuid:code>/move",play_modes.run_move),path("api/challenges/<uuid:code>/stop",play_modes.stop_run),
 path("api/leagues",play_modes.leagues),path("api/watch",play_modes.watch_list),path("api/watch/<uuid:code>",play_modes.watch),path("api/room/<uuid:code>/watch",play_modes.watch_consent),
 path("api/room/<uuid:code>/retry",analysis.retry_position),path("api/room/<uuid:code>/retry/move",analysis.retry_move),
]
