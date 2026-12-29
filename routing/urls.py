from django.urls import path

from . import views

urlpatterns = [
    path("api/health/", views.health, name="health"),
    path("api/routes/", views.routes, name="routes"),
    path("api/heatmap/", views.heatmap, name="heatmap"),
]
