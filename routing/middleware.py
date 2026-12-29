"""Minimal CORS support for the separately-hosted frontend.

The API is public and read-only and never uses cookies or credentials,
so allowed origins are echoed without ``Access-Control-Allow-Credentials``.
Origins come from ``CORS_ALLOWED_ORIGINS`` (comma-separated, ``*`` for
the open demo); restrict them in production. Preflight ``OPTIONS``
requests for ``/api/`` paths are answered here.
"""

from django.conf import settings
from django.http import HttpRequest, HttpResponse


class CorsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        origin = request.headers.get("Origin", "")
        allowed = self._allowed_origin(origin)
        if request.method == "OPTIONS" and request.path.startswith("/api/") \
                and "Access-Control-Request-Method" in request.headers:
            response = HttpResponse(status=204)
        else:
            response = self.get_response(request)
        if allowed:
            response["Access-Control-Allow-Origin"] = allowed
            response["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            response["Access-Control-Allow-Headers"] = "Content-Type"
            response["Access-Control-Max-Age"] = "86400"
            response["Vary"] = "Origin"
        return response

    @staticmethod
    def _allowed_origin(origin: str) -> str:
        if not origin:
            return ""
        configured = getattr(settings, "CORS_ALLOWED_ORIGINS", ["*"])
        if "*" in configured:
            return "*"
        return origin if origin in configured else ""
