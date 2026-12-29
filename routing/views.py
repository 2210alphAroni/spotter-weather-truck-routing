"""HTTP layer: thin views over routing.services.

Success responses keep their documented shape. Every error uses one
consistent JSON format::

    {"error": "<human-readable message>", "code": "<machine code>",
     "status": <http status>}

No debug information, stack traces, or internal details are ever
returned to the client; details go to the server log instead. Upstream
failures are reported with one generic 502 message.
"""

import json
import logging

from django.core.exceptions import RequestDataTooBig
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from .ratelimit import allow_request
from .services import (
    NoRouteError,
    UpstreamError,
    ValidationError,
    build_heatmap,
    build_routes,
)

logger = logging.getLogger("routing.views")

MAX_BODY_BYTES = 16 * 1024


def error_response(message: str, code: str, status: int) -> JsonResponse:
    """Build the single consistent error shape used by every endpoint."""
    return JsonResponse(
        {"error": message, "code": code, "status": status}, status=status
    )


def method_not_allowed(request: HttpRequest, allowed: list[str]) -> JsonResponse:
    response = error_response(
        f"Method {request.method} is not allowed here. Use {' or '.join(allowed)}.",
        "method_not_allowed",
        405,
    )
    response["Allow"] = ", ".join(allowed)
    return response


def _rate_limited(request: HttpRequest) -> JsonResponse | None:
    if allow_request(request):
        return None
    logger.warning("rate limit exceeded for client")
    return error_response(
        "Too many requests. Please retry in a minute.", "rate_limited", 429
    )


def _handle_errors(build) -> JsonResponse:
    try:
        result = build()
    except ValidationError as exc:
        logger.warning("validation rejected: %s", exc)
        return error_response(str(exc), "validation_error", 400)
    except NoRouteError as exc:
        logger.warning("no feasible route: %s", exc)
        return error_response(str(exc), "no_route", 400)
    except UpstreamError as exc:
        # Message is already generic/client-safe; cause is logged in services.
        return error_response(str(exc), "upstream_error", 502)
    except Exception:  # pragma: no cover - last-resort guard, no detail leaks
        logger.exception("unexpected error while handling request")
        return error_response("Internal server error.", "internal_error", 500)
    return JsonResponse(result)


def health(request: HttpRequest) -> HttpResponse:
    """Liveness probe: GET /api/health/."""
    if request.method != "GET":
        return method_not_allowed(request, ["GET"])
    return JsonResponse({"status": "ok"})


@csrf_exempt  # Public, unauthenticated, read-only computation API; no cookies
# are read or set, so there is no CSRF surface.
def routes(request: HttpRequest) -> HttpResponse:
    """POST /api/routes/ -> up to 3 weather-scored route alternatives."""
    if request.method != "POST":
        return method_not_allowed(request, ["POST"])
    limited = _rate_limited(request)
    if limited is not None:
        return limited
    try:
        body_bytes = request.body
    except RequestDataTooBig:
        return error_response("Request body is too large.", "payload_too_large", 413)
    if len(body_bytes) > MAX_BODY_BYTES:
        return error_response("Request body is too large.", "payload_too_large", 413)
    try:
        body = json.loads(body_bytes or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        logger.warning("rejected malformed JSON body")
        return error_response("Request body must be valid JSON.", "invalid_json", 400)
    if not isinstance(body, dict):
        return error_response("Request body must be a JSON object.", "invalid_json", 400)

    response = _handle_errors(lambda: build_routes(
        body.get("origin"),
        body.get("destination"),
        body.get("departure"),
        body.get("load_weight_lb"),
        body.get("sample_interval_miles"),
    ))
    if response.status_code == 200:
        logger.info("routes planned successfully")
    return response


@csrf_exempt  # See routes(): public read-only API, no cookies involved.
def heatmap(request: HttpRequest) -> HttpResponse:
    """GET /api/heatmap/?origin=&destination=&hour_offset=&load_weight_lb="""
    if request.method != "GET":
        return method_not_allowed(request, ["GET"])
    limited = _rate_limited(request)
    if limited is not None:
        return limited
    return _handle_errors(lambda: build_heatmap(
        request.GET.get("origin"),
        request.GET.get("destination"),
        request.GET.get("hour_offset"),
        request.GET.get("load_weight_lb"),
    ))


def not_found(request: HttpRequest, exception: Exception | None = None) -> JsonResponse:
    """JSON 404 (handler404) so API clients never receive an HTML error page."""
    return error_response("The requested resource was not found.", "not_found", 404)


def server_error(request: HttpRequest) -> JsonResponse:
    """JSON 500 (handler500); no internals are exposed."""
    logger.exception("unhandled server error")
    return error_response("Internal server error.", "internal_error", 500)
