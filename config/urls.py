from django.urls import path
from game import views, social
urlpatterns = [
 path("", views.home), path("health", views.health), path("api/auth", views.auth),
 path("api/new", views.new), path("api/join", views.join),
 path("api/room/<uuid:code>", views.room), path("api/room/<uuid:code>/move", views.move),
 path("api/room/<uuid:code>/resign", views.resign), path("api/history", views.history),
 path("api/profile",social.profile), path("api/friends",social.friends),
 path("api/friends/request",social.friend_request),path("api/friends/<int:pk>",social.friend_profile),
 path("api/friends/<int:pk>/action",social.friend_action),
 path("api/room/<uuid:code>/draw",social.draw),path("api/room/<uuid:code>/rematch",social.rematch),
 path("api/lessons",social.lessons),path("api/lessons/<slug:key>/move",social.lesson_move),
]
