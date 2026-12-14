from django.urls import path
from game import views
urlpatterns = [
 path("", views.home), path("health", views.health), path("api/auth", views.auth),
 path("api/new", views.new), path("api/join", views.join),
 path("api/room/<uuid:code>", views.room), path("api/room/<uuid:code>/move", views.move),
 path("api/room/<uuid:code>/resign", views.resign), path("api/history", views.history),
]
