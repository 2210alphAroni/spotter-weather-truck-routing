"""Root URL configuration; JSON error handlers for 404/500."""

from django.urls import include, path

from routing import views

urlpatterns = [path("", include("routing.urls"))]

handler404 = views.not_found
handler500 = views.server_error
