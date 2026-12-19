from django.contrib import admin
from django.urls import include, path

from .api import api

# Public means reachable through Caddy, not exempt from authentication.
public_urlpatterns = [
    path("_allauth/", include("allauth.headless.urls")),
    path("api/v1/", api.urls),
]

internal_urlpatterns = [
    path("admin/", admin.site.urls),
]

urlpatterns = public_urlpatterns + internal_urlpatterns
