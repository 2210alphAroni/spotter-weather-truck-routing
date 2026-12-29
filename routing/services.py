"""Core logic: offline location resolution, OSRM alternatives, weather risk.

External calls per uncached request are deliberately minimal:

* ``POST /api/routes/`` -- ONE OSRM call (``alternatives=3``) and ONE
  batched multi-location Open-Meteo call covering every checkpoint of
  every route. Both responses are cached with a short TTL. The single
  weather call is split only if Open-Meteo rejects the URL as too long
  (HTTP 414, seen on coast-to-coast routes at a 10-mile interval). If
  the forecast API fails (e.g. HTTP 429, free daily quota exhausted),
  the same batched request falls back to the Open-Meteo ensemble API
  on its separate quota, then to the last cached series for the same
  points; if none is available the request fails honestly.
* ``GET /api/heatmap/`` -- the same cached OSRM call plus ONE batched
  Open-Meteo call for the whole corridor grid.

Origin/destination resolution is offline (GeoNames-derived CSV in
``data/``), so there is no geocoding call at runtime.

Risk model (exact thresholds; lower bound inclusive, upper bound
exclusive except the severe rain/snow upper bounds, which are inclusive):

===========  ========  ==========  =======  =========  ==========
factor       low       moderate    high     severe     no_travel
===========  ========  ==========  =======  =========  ==========
wind (mph)   <25       25-34       35-44    45-54      >=55
rain (in/hr) <0.10     0.10-0.25   0.25-0.50 0.50-1.00 >1.00
snow (in/hr) <0.5      0.5-1.0     1.0-2.0  2.0-3.0    >3.0
===========  ========  ==========  =======  =========  ==========

A checkpoint's risk is the worst of its three factors, then load
escalation applies: wind >=55 mph is no_travel at any load; wind
45-54 mph with load >30,000 lb is no_travel; wind 35-44 mph with load
>40,000 lb is at least severe. ``risk_score`` is the level normalised
to 0..1 (low=0, moderate=0.25, high=0.5, severe=0.75, no_travel=1).

Recommendation ordering is lexicographic on
``(no_travel_miles, severe_miles, high_miles, average_risk, duration)``.
No-travel miles dominate absolutely: a route with any no-travel miles
never beats a route with none, however much faster or otherwise calmer
it is. Only when the dangerous-mile counts tie do average risk and
then duration decide.
"""

import bisect
import csv
import itertools
import json
import logging
import math
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from django.conf import settings

logger = logging.getLogger("routing.services")

DATA_DIR = Path(settings.BASE_DIR) / "data"

OSRM_BASE = "https://router.project-osrm.org/route/v1/driving"
OPEN_METEO_BASE = "https://api.open-meteo.com/v1/forecast"
# Fallback weather source on a separate Open-Meteo quota: the ensemble
# API's control run carries the same hourly variable names and units as
# the forecast API, so the same parser and risk rules apply unchanged.
OPEN_METEO_ENSEMBLE_BASE = "https://ensemble-api.open-meteo.com/v1/ensemble"
OPEN_METEO_ENSEMBLE_MODEL = "gfs_seamless"
USER_AGENT = "spotter-weather-truck-routing/1.0 (assessment)"
UPSTREAM_TIMEOUT_SECONDS = 15
MAX_UPSTREAM_BYTES = 32 * 1024 * 1024

EARTH_RADIUS_MILES = 3958.8
METERS_PER_MILE = 1609.344
MAX_GEOMETRY_POINTS = 800
MAX_HEATMAP_POINTS = 400
HEATMAP_OFFSETS_MILES = (-50.0, -25.0, 0.0, 25.0, 50.0)
HEATMAP_SPACING_MILES = 25.0

RISK_LEVELS = ("low", "moderate", "high", "severe", "no_travel")
ALLOWED_INTERVALS = (10, 25, 50)
MAX_LOAD_LB = 80_000.0
GENERIC_UPSTREAM_MESSAGE = (
    "The routing or weather service is unavailable right now; please retry."
)


class ValidationError(ValueError):
    """Bad user input -> HTTP 400."""


class NoRouteError(ValueError):
    """No driving route exists -> HTTP 400."""


class UpstreamError(RuntimeError):
    """Routing/weather service failure -> generic HTTP 502."""

    def __init__(self, message: str = GENERIC_UPSTREAM_MESSAGE,
                 status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


# --------------------------------------------------------------------------
# Offline location resolution
# --------------------------------------------------------------------------

def _normalize(name: str) -> str:
    name = name.lower().strip()
    name = re.sub(r"[.'-]", " ", name)
    name = re.sub(r"\s+", " ", name)
    for short, long in (("st ", "saint "), ("ft ", "fort "), ("mt ", "mount ")):
        if name.startswith(short):
            name = long + name[len(short):]
    return name


@lru_cache(maxsize=1)
def load_cities() -> dict[tuple[str, str], dict[str, Any]]:
    cities: dict[tuple[str, str], dict[str, Any]] = {}
    with (DATA_DIR / "cities.csv").open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            entry = {
                "label": f"{row['city']}, {row['state']}",
                "lat": float(row["lat"]),
                "lng": float(row["lng"]),
                "population": int(row["population"] or 0),
            }
            keys = [(_normalize(row["city"]), row["state"].upper())]
            keys += [(alias, row["state"].upper())
                     for alias in (row.get("aliases") or "").split("|") if alias]
            for key in keys:
                if key not in cities or entry["population"] > cities[key]["population"]:
                    cities[key] = entry
    return cities


_COORD_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")


def resolve_location(value: Any, field: str) -> dict[str, Any]:
    """Resolve 'City, ST' offline, or accept a raw 'lat,lng' pair (USA only)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValidationError(
            f"'{field}' is required. Use 'City, ST' (e.g. 'Dallas, TX') or 'lat,lng'."
        )
    if isinstance(value, (list, tuple)) and len(value) == 2:
        value = f"{value[0]},{value[1]}"
    if not isinstance(value, str):
        raise ValidationError(f"'{field}' must be a string: 'City, ST' or 'lat,lng'.")
    value = value.strip()
    if len(value) > 100:
        raise ValidationError(f"'{field}' is too long.")

    match = _COORD_RE.match(value)
    if match:
        lat, lng = float(match.group(1)), float(match.group(2))
        _check_us_bounds(lat, lng, field)
        return {"label": f"{lat:.5f},{lng:.5f}", "lat": lat, "lng": lng}

    if "," not in value:
        raise ValidationError(
            f"'{field}' must include a state, e.g. 'Dallas, TX', or be 'lat,lng'.")
    city_part, state_part = value.rsplit(",", 1)
    state = state_part.strip().upper()
    if len(state) != 2:
        raise ValidationError(f"'{field}': state must be a 2-letter code, e.g. 'Dallas, TX'.")
    hit = load_cities().get((_normalize(city_part), state))
    if not hit:
        raise ValidationError(
            f"'{field}': could not find '{value}' in the offline US city dataset. "
            "Check the spelling/state, or pass 'lat,lng' instead.")
    return {"label": hit["label"], "lat": hit["lat"], "lng": hit["lng"]}


def _check_us_bounds(lat: float, lng: float, field: str) -> None:
    if not (18.0 <= lat <= 72.0 and -172.0 <= lng <= -66.0):
        raise ValidationError(f"'{field}' coordinates must be inside the USA.")


# --------------------------------------------------------------------------
# Input validation
# --------------------------------------------------------------------------

def parse_departure(value: Any, now: datetime) -> datetime:
    """ISO-8601 departure within the next 48 hours (1 hour past allowed)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValidationError(
            "'departure' is required as an ISO-8601 timestamp, "
            "e.g. '2026-12-30T08:00:00Z'.")
    if not isinstance(value, str):
        raise ValidationError("'departure' must be an ISO-8601 timestamp string.")
    text = value.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00").replace("z", "+00:00"))
    except ValueError:
        raise ValidationError(
            "'departure' must be an ISO-8601 timestamp, e.g. '2026-12-30T08:00:00Z'."
        ) from None
    if parsed.tzinfo is None:  # naive timestamps are read as UTC
        parsed = parsed.replace(tzinfo=UTC)
    parsed = parsed.astimezone(UTC)
    if parsed < now - timedelta(hours=1) or parsed > now + timedelta(hours=48):
        raise ValidationError(
            "'departure' must be within the next 48 hours "
            "(up to 1 hour in the past is allowed).")
    return parsed


def _parse_number(value: Any, field: str) -> float:
    if isinstance(value, bool) or value is None:
        raise ValidationError(f"'{field}' must be a number.")
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            raise ValidationError(f"'{field}' must be a number.") from None
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValidationError(f"'{field}' must be a finite number.")
    return float(value)


def parse_load(value: Any, *, required: bool) -> float:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ValidationError("'load_weight_lb' is required (0 to 80000).")
        return 0.0
    load = _parse_number(value, "load_weight_lb")
    if not 0.0 <= load <= MAX_LOAD_LB:
        raise ValidationError("'load_weight_lb' must be between 0 and 80000.")
    return load


def parse_interval(value: Any) -> int:
    if value is None or (isinstance(value, str) and not value.strip()):
        return 25
    interval = _parse_number(value, "sample_interval_miles")
    if interval not in ALLOWED_INTERVALS:
        raise ValidationError("'sample_interval_miles' must be one of 10, 25, 50.")
    return int(interval)


def parse_hour_offset(value: Any) -> int:
    if value is None or (isinstance(value, str) and not value.strip()):
        return 0
    offset = _parse_number(value, "hour_offset")
    if offset != int(offset) or not 0 <= offset <= 48:
        raise ValidationError("'hour_offset' must be a whole number from 0 to 48.")
    return int(offset)


# --------------------------------------------------------------------------
# Upstream HTTP + TTL caches
# --------------------------------------------------------------------------

def _get_json(url: str, service: str) -> Any:
    """GET JSON from a fixed upstream; failures become a generic 502.

    Only the service name and HTTP status are logged -- never the URL
    (it contains coordinates) and never upstream response bodies.
    """
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=UPSTREAM_TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_UPSTREAM_BYTES + 1)
    except urllib.error.HTTPError as exc:
        logger.warning("%s returned HTTP %s", service, exc.code)
        raise UpstreamError(status=exc.code) from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        logger.error("%s request failed: %s", service, type(exc).__name__)
        raise UpstreamError() from exc
    if len(raw) > MAX_UPSTREAM_BYTES:
        logger.error("%s returned an oversized response", service)
        raise UpstreamError()
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.error("%s returned invalid JSON", service)
        raise UpstreamError() from exc


class _TTLCache:
    """Tiny thread-safe TTL cache; per process, like the rate limiter."""

    def __init__(self, max_entries: int = 256) -> None:
        self._entries: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self._max_entries = max_entries

    def get(self, key: Any) -> Any | None:
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry[0] <= now:
                # Kept (bounded by max_entries) so get_stale can serve
                # it during an upstream outage; never served as fresh.
                return None
            return entry[1]

    def get_stale(self, key: Any) -> Any | None:
        """Last stored value even past its TTL (outage fallback only)."""
        with self._lock:
            entry = self._entries.get(key)
            return entry[1] if entry is not None else None

    def set(self, key: Any, value: Any, ttl_seconds: float) -> None:
        if ttl_seconds <= 0:
            return
        with self._lock:
            if len(self._entries) >= self._max_entries:
                self._entries.clear()
            self._entries[key] = (time.monotonic() + ttl_seconds, value)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


_route_cache = _TTLCache()
_weather_cache = _TTLCache()


def clear_caches() -> None:
    """Drop cached upstream responses (used by tests)."""
    _route_cache.clear()
    _weather_cache.clear()


# --------------------------------------------------------------------------
# Routing: one OSRM call with alternatives=3, cached
# --------------------------------------------------------------------------

def fetch_routes(origin: dict[str, Any], destination: dict[str, Any]) -> list[dict[str, Any]]:
    """Up to 3 route alternatives from a single OSRM call (TTL-cached)."""
    key = (round(origin["lat"], 4), round(origin["lng"], 4),
           round(destination["lat"], 4), round(destination["lng"], 4))
    cached = _route_cache.get(key)
    if cached is not None:
        return cached

    coords = f"{origin['lng']},{origin['lat']};{destination['lng']},{destination['lat']}"
    url = (f"{OSRM_BASE}/{coords}"
           "?alternatives=3&overview=full&geometries=geojson&steps=false")
    try:
        payload = _get_json(url, "OSRM")
    except UpstreamError as exc:
        if exc.status == 400:  # OSRM: unroutable / no route between points
            raise NoRouteError(
                "No driving route found between origin and destination.") from exc
        raise
    if not isinstance(payload, dict):
        raise UpstreamError()
    if payload.get("code") == "NoRoute" or not payload.get("routes"):
        if payload.get("code") in ("NoRoute", "NoSegment"):
            raise NoRouteError("No driving route found between origin and destination.")
        logger.error("OSRM returned no routes (code=%s)", payload.get("code"))
        raise UpstreamError()

    routes = []
    for route in payload["routes"][:3]:
        geometry = route.get("geometry") or {}
        coordinates = geometry.get("coordinates")
        distance = route.get("distance")
        duration = route.get("duration")
        if (
            geometry.get("type") != "LineString"
            or not isinstance(coordinates, list)
            or len(coordinates) < 2
            or not isinstance(distance, (int, float)) or distance <= 0
            or not isinstance(duration, (int, float)) or duration <= 0
            or not all(isinstance(c, (list, tuple)) and len(c) >= 2
                       and isinstance(c[0], (int, float))
                       and isinstance(c[1], (int, float)) for c in coordinates)
        ):
            logger.error("OSRM returned an unexpected route shape")
            raise UpstreamError()
        routes.append({
            "distance_miles": distance / METERS_PER_MILE,
            "duration_seconds": float(duration),
            "coordinates": [(float(c[0]), float(c[1])) for c in coordinates],  # (lng, lat)
        })
    _route_cache.set(key, routes, settings.ROUTE_CACHE_TTL_SECONDS)
    return routes


# --------------------------------------------------------------------------
# Geometry helpers
# --------------------------------------------------------------------------

def haversine_miles(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(a))


def _bearing_degrees(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlmb = math.radians(lng2 - lng1)
    y = math.sin(dlmb) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dlmb)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def destination_point(lat: float, lng: float, bearing_deg: float,
                      miles: float) -> tuple[float, float]:
    """Point ``miles`` from (lat, lng) along ``bearing_deg`` (great circle)."""
    angular = miles / EARTH_RADIUS_MILES
    bearing = math.radians(bearing_deg)
    p1, l1 = math.radians(lat), math.radians(lng)
    p2 = math.asin(math.sin(p1) * math.cos(angular)
                   + math.cos(p1) * math.sin(angular) * math.cos(bearing))
    l2 = l1 + math.atan2(math.sin(bearing) * math.sin(angular) * math.cos(p1),
                         math.cos(angular) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540.0) % 360.0 - 180.0


class _RouteLine:
    """Route geometry with cumulative miles, for mile-marker lookups."""

    def __init__(self, coordinates: list[tuple[float, float]], distance_miles: float):
        self.coordinates = coordinates  # (lng, lat)
        self.distance_miles = distance_miles
        self.cumulative = [0.0]
        for (lng1, lat1), (lng2, lat2) in itertools.pairwise(coordinates):
            self.cumulative.append(
                self.cumulative[-1] + haversine_miles(lat1, lng1, lat2, lng2))
        self.geometry_miles = self.cumulative[-1] or distance_miles

    def point_at_mile(self, mile: float) -> tuple[float, float, float]:
        """(lat, lng, bearing_deg) at ``mile`` along the route.

        The mile marker is scaled onto the geometry so mile 0 and the
        destination land exactly on the geometry endpoints even when the
        haversine geometry length differs slightly from OSRM's distance.
        """
        fraction = min(max(mile / self.distance_miles, 0.0), 1.0)
        target = fraction * self.geometry_miles
        idx = bisect.bisect_right(self.cumulative, target) - 1
        idx = min(max(idx, 0), len(self.coordinates) - 2)
        lng1, lat1 = self.coordinates[idx]
        lng2, lat2 = self.coordinates[idx + 1]
        segment = self.cumulative[idx + 1] - self.cumulative[idx]
        t = 0.0 if segment <= 0 else (target - self.cumulative[idx]) / segment
        lat = lat1 + (lat2 - lat1) * t
        lng = lng1 + (lng2 - lng1) * t
        return lat, lng, _bearing_degrees(lat1, lng1, lat2, lng2)


def simplify_geometry(coordinates: list[tuple[float, float]],
                      max_points: int = MAX_GEOMETRY_POINTS) -> list[list[float]]:
    """Douglas-Peucker simplification to at most ``max_points`` [lng, lat]."""
    points = coordinates
    if len(points) > 4000:  # stride first so DP stays fast on long routes
        step = math.ceil(len(points) / 4000)
        points = points[::step]
        if points[-1] != coordinates[-1]:
            points.append(coordinates[-1])
    if len(points) > max_points:
        tolerance = 0.0005  # degrees, ~55 m; grows until the cap is met
        simplified = points
        while len(simplified) > max_points and tolerance <= 0.05:
            simplified = _douglas_peucker(points, tolerance)
            tolerance *= 1.7
        points = simplified
    if len(points) > max_points:  # final guarantee
        step = math.ceil(len(points) / max_points)
        points = points[::step]
        if points[-1] != coordinates[-1]:
            points.append(coordinates[-1])
    return [[round(lng, 5), round(lat, 5)] for lng, lat in points]


def _douglas_peucker(points: list[tuple[float, float]],
                     tolerance: float) -> list[tuple[float, float]]:
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        start, end = stack.pop()
        lng1, lat1 = points[start]
        lng2, lat2 = points[end]
        # Scale longitude by cos(lat) so tolerance is roughly isotropic.
        scale = math.cos(math.radians((lat1 + lat2) / 2))
        dx, dy = (lng2 - lng1) * scale, lat2 - lat1
        length = math.hypot(dx, dy)
        worst_idx, worst_dist = -1, tolerance
        for i in range(start + 1, end):
            lng, lat = points[i]
            if length == 0:
                dist = math.hypot((lng - lng1) * scale, lat - lat1)
            else:
                dist = abs(dy * (lng - lng1) * scale - dx * (lat - lat1)) / length
            if dist > worst_dist:
                worst_idx, worst_dist = i, dist
        if worst_idx >= 0:
            keep[worst_idx] = True
            stack.append((start, worst_idx))
            stack.append((worst_idx, end))
    return [point for point, kept in zip(points, keep, strict=True) if kept]


# --------------------------------------------------------------------------
# Risk classification
# --------------------------------------------------------------------------

def wind_level(wind_mph: float) -> int:
    if wind_mph < 25:
        return 0
    if wind_mph < 35:
        return 1
    if wind_mph < 45:
        return 2
    if wind_mph < 55:
        return 3
    return 4


def rain_level(rain_in_hr: float) -> int:
    if rain_in_hr < 0.10:
        return 0
    if rain_in_hr < 0.25:
        return 1
    if rain_in_hr < 0.50:
        return 2
    if rain_in_hr <= 1.00:  # severe upper bound inclusive
        return 3
    return 4


def snow_level(snow_in_hr: float) -> int:
    if snow_in_hr < 0.5:
        return 0
    if snow_in_hr < 1.0:
        return 1
    if snow_in_hr < 2.0:
        return 2
    if snow_in_hr <= 3.0:  # severe upper bound inclusive
        return 3
    return 4


def classify_level(wind_mph: float, rain_in_hr: float, snow_in_hr: float,
                   load_weight_lb: float) -> int:
    """Worst-factor risk level 0..4 with load escalation on wind."""
    level = max(wind_level(wind_mph), rain_level(rain_in_hr), snow_level(snow_in_hr))
    if wind_mph >= 55:
        level = 4  # no travel at any load
    elif wind_mph >= 45 and load_weight_lb > 30_000:
        level = 4
    elif wind_mph >= 35 and load_weight_lb > 40_000:
        level = max(level, 3)
    return level


def risk_label(level: int) -> str:
    return RISK_LEVELS[level]


def risk_score(level: int) -> float:
    return level / 4.0


# --------------------------------------------------------------------------
# Weather: one batched multi-location Open-Meteo call, cached
# --------------------------------------------------------------------------

def fetch_weather(points: list[tuple[float, float]]) -> list[dict[str, Any]]:
    """Hourly forecast series aligned with ``points`` [(lat, lng), ...].

    Near-identical points (same 3-decimal rounding, e.g. checkpoints
    shared by alternative routes) are de-duplicated before the single
    batched call. Rain is converted mm -> in (/25.4) and snowfall
    cm -> in (/2.54); wind is requested directly in mph.
    """
    unique = sorted({(round(lat, 3), round(lng, 3)) for lat, lng in points})
    key = tuple(unique)
    series_by_point = _weather_cache.get(key)
    if series_by_point is None:
        try:
            series_by_point = _fetch_weather_points(unique)
        except UpstreamError:
            # Both weather sources failed: serve the last cached series
            # for these exact points if one exists, else fail honestly.
            stale = _weather_cache.get_stale(key)
            if stale is None:
                raise
            logger.warning("Weather sources unavailable; serving cached series")
            series_by_point = stale
        else:
            _weather_cache.set(key, series_by_point,
                               settings.WEATHER_CACHE_TTL_SECONDS)
    return [series_by_point[(round(lat, 3), round(lng, 3))] for lat, lng in points]


def _fetch_weather_points(unique: list[tuple[float, float]]) -> dict[tuple[float, float], Any]:
    """Batched weather for ``unique`` points, with an ensemble fallback.

    The forecast API is tried first. If it fails -- notably HTTP 429
    when the free daily quota for the server's egress IP is exhausted --
    the same request goes to the ensemble API (separate quota; its
    control run has identical hourly names/units, so parsing and risk
    rules are unchanged). If both fail, the error propagates: weather
    is never fabricated.
    """
    try:
        return _fetch_weather_batch(unique, OPEN_METEO_BASE, "")
    except UpstreamError as exc:
        logger.warning(
            "Open-Meteo forecast failed (status=%s); trying ensemble fallback",
            exc.status)
    return _fetch_weather_batch(
        unique, OPEN_METEO_ENSEMBLE_BASE,
        f"&models={OPEN_METEO_ENSEMBLE_MODEL}")


def _fetch_weather_batch(unique: list[tuple[float, float]], base: str,
                         extra_params: str) -> dict[tuple[float, float], Any]:
    """One batched call to ``base`` for ``unique`` points.

    Only if the provider rejects the request URL as too long (HTTP 414,
    possible with ~800+ checkpoints) is the batch split in half and
    retried against the same source, so very long routes still succeed
    instead of failing.
    """
    latitudes = ",".join(f"{lat:.3f}" for lat, _ in unique)
    longitudes = ",".join(f"{lng:.3f}" for _, lng in unique)
    url = (f"{base}?latitude={latitudes}&longitude={longitudes}"
           "&hourly=wind_speed_10m,rain,snowfall"
           f"&wind_speed_unit=mph&timezone=UTC&forecast_days=3{extra_params}")
    try:
        payload = _get_json(url, "Open-Meteo")
    except UpstreamError as exc:
        if exc.status == 414 and len(unique) > 1:
            middle = len(unique) // 2
            logger.warning("Open-Meteo URL too long for %d points; splitting batch",
                           len(unique))
            merged = _fetch_weather_batch(unique[:middle], base, extra_params)
            merged.update(_fetch_weather_batch(unique[middle:], base, extra_params))
            return merged
        raise
    # Multi-location responses are a list; a single location is an object.
    entries = payload if isinstance(payload, list) else [payload]
    if len(entries) != len(unique):
        logger.error("Open-Meteo returned %d locations for %d points",
                     len(entries), len(unique))
        raise UpstreamError()
    return {point: _parse_weather_series(entry)
            for point, entry in zip(unique, entries, strict=True)}


def _parse_weather_series(entry: Any) -> dict[str, Any]:
    hourly = entry.get("hourly") if isinstance(entry, dict) else None
    if not isinstance(hourly, dict):
        logger.error("Open-Meteo returned an unexpected payload shape")
        raise UpstreamError()
    times_raw = hourly.get("time")
    wind = hourly.get("wind_speed_10m")
    rain = hourly.get("rain")
    snow = hourly.get("snowfall")
    if not all(isinstance(v, list) for v in (times_raw, wind, rain, snow)) \
            or not times_raw \
            or not (len(times_raw) == len(wind) == len(rain) == len(snow)):
        logger.error("Open-Meteo hourly arrays are missing or misaligned")
        raise UpstreamError()
    try:
        times = [datetime.fromisoformat(t).replace(tzinfo=UTC) for t in times_raw]
    except (TypeError, ValueError) as exc:
        logger.error("Open-Meteo returned unparseable forecast times")
        raise UpstreamError() from exc

    def clean(values: list[Any], divisor: float) -> list[float]:
        return [max(0.0, float(v)) / divisor if isinstance(v, (int, float)) else 0.0
                for v in values]

    return {
        "times": times,
        "wind_mph": clean(wind, 1.0),
        "rain_in_hr": clean(rain, 25.4),   # mm -> inches
        "snow_in_hr": clean(snow, 2.54),   # cm -> inches
    }


def weather_at(series: dict[str, Any], when: datetime) -> tuple[float, float, float]:
    """(wind_mph, rain_in_hr, snow_in_hr) for the forecast hour nearest ``when``."""
    times = series["times"]
    idx = bisect.bisect_left(times, when)
    candidates = [i for i in (idx - 1, idx) if 0 <= i < len(times)]
    nearest = min(candidates, key=lambda i: abs((times[i] - when).total_seconds()))
    return (series["wind_mph"][nearest], series["rain_in_hr"][nearest],
            series["snow_in_hr"][nearest])


# --------------------------------------------------------------------------
# Route planning
# --------------------------------------------------------------------------

def _iso_z(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _checkpoint_miles(distance_miles: float, interval: int) -> list[float]:
    miles = []
    mile = 0.0
    while mile < distance_miles - 1e-9:
        miles.append(mile)
        mile += interval
    miles.append(distance_miles)  # destination checkpoint
    return miles


def summarize(checkpoints: list[dict[str, Any]], distance_miles: float) -> dict[str, Any]:
    """Per-risk segment miles; each segment takes its start checkpoint's risk.

    The destination checkpoint starts no segment, so it contributes to
    ``max_risk`` but not to the mile buckets. Buckets sum to the route
    distance (rounding is reconciled onto the largest bucket).
    """
    buckets = [0.0] * 5
    weighted_level = 0.0
    for current, following in itertools.pairwise(checkpoints):
        segment = following["mile"] - current["mile"]
        buckets[current["level"]] += segment
        weighted_level += segment * current["level"]
    average_level = weighted_level / distance_miles if distance_miles else 0.0

    rounded = [round(bucket, 2) for bucket in buckets]
    drift = round(round(distance_miles, 2) - sum(rounded), 2)
    if drift and rounded:
        largest = max(range(5), key=lambda i: rounded[i])
        rounded[largest] = round(rounded[largest] + drift, 2)

    summary = {f"{label}_miles": rounded[level]
               for level, label in enumerate(RISK_LEVELS)}
    summary["average_risk"] = risk_label(min(4, int(average_level + 0.5)))
    summary["average_risk_score"] = round(average_level / 4.0, 3)
    summary["max_risk"] = risk_label(max(cp["level"] for cp in checkpoints))
    return summary


def recommendation_key(route: dict[str, Any]) -> tuple[float, float, float, float, float]:
    """Lexicographic safety-first ordering; no-travel miles dominate.

    A route with any no-travel miles can never outrank a route with
    none, even if it is far faster: dangerous miles are compared
    before average risk, and duration is only the final tie-breaker.
    """
    summary = route["summary"]
    return (
        summary["no_travel_miles"],
        summary["severe_miles"],
        summary["high_miles"],
        summary["average_risk_score"],
        route["duration_hours"],
    )


def build_routes(origin_value: Any, destination_value: Any, departure_value: Any,
                 load_value: Any, interval_value: Any,
                 now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    origin = resolve_location(origin_value, "origin")
    destination = resolve_location(destination_value, "destination")
    if haversine_miles(origin["lat"], origin["lng"],
                       destination["lat"], destination["lng"]) < 1.0:
        raise ValidationError("Origin and destination must be different places.")
    departure = parse_departure(departure_value, now)
    load = parse_load(load_value, required=True)
    interval = parse_interval(interval_value)

    raw_routes = fetch_routes(origin, destination)

    # Build every checkpoint of every route first, then fetch all of
    # their weather in ONE batched Open-Meteo call.
    prepared = []
    all_points: list[tuple[float, float]] = []
    for raw in raw_routes:
        line = _RouteLine(raw["coordinates"], raw["distance_miles"])
        duration_hours = raw["duration_seconds"] / 3600.0
        checkpoints = []
        for mile in _checkpoint_miles(raw["distance_miles"], interval):
            lat, lng, _bearing = line.point_at_mile(mile)
            eta = departure + timedelta(
                hours=duration_hours * (mile / raw["distance_miles"]))
            checkpoints.append({"mile": mile, "lat": lat, "lng": lng, "eta": eta})
            all_points.append((lat, lng))
        prepared.append((raw, checkpoints))
    weather = fetch_weather(all_points)

    routes = []
    weather_iter = iter(weather)
    forecast_clamped = False
    for index, (raw, checkpoints) in enumerate(prepared, start=1):
        duration_hours = raw["duration_seconds"] / 3600.0
        for checkpoint in checkpoints:
            series = next(weather_iter)
            if checkpoint["eta"] > series["times"][-1] + timedelta(minutes=30):
                forecast_clamped = True
            wind, rain, snow = weather_at(series, checkpoint["eta"])
            level = classify_level(wind, rain, snow, load)
            checkpoint.update({
                "wind_mph": wind, "rain_in_hr": rain, "snow_in_hr": snow,
                "level": level,
            })
        routes.append({
            "id": f"route-{index}",
            "distance_miles": round(raw["distance_miles"], 2),
            "duration_hours": round(duration_hours, 2),
            "eta": _iso_z(departure + timedelta(hours=duration_hours)),
            "geometry": simplify_geometry(raw["coordinates"]),
            "checkpoints": [{
                "mile": round(cp["mile"], 2),
                "lat": round(cp["lat"], 5),
                "lng": round(cp["lng"], 5),
                "eta": _iso_z(cp["eta"]),
                "wind_mph": round(cp["wind_mph"], 1),
                "rain_in_hr": round(cp["rain_in_hr"], 3),
                "snow_in_hr": round(cp["snow_in_hr"], 3),
                "risk": risk_label(cp["level"]),
                "risk_score": risk_score(cp["level"]),
            } for cp in checkpoints],
            "summary": summarize(checkpoints, raw["distance_miles"]),
            "recommended": False,
        })

    recommended = min(routes, key=recommendation_key)
    recommended["recommended"] = True

    assumptions = [
        "Routes and drive times come from OSRM's driving profile; truck-specific "
        "restrictions (height, weight, hazmat) are not modelled.",
        f"Weather is sampled every {interval} miles at the forecast hour nearest "
        "each checkpoint ETA; ETA assumes steady progress over the route duration.",
        "Each segment's miles are attributed to the risk at its starting "
        "checkpoint, so summary miles sum to the route distance.",
        "risk_score is the risk level normalised to 0..1 (low 0, moderate 0.25, "
        "high 0.5, severe 0.75, no_travel 1); average_risk is the mile-weighted "
        "average level, rounded to the nearest label.",
        "Load escalation: wind 45-54 mph with load over 30,000 lb is no_travel; "
        "wind 35-44 mph with load over 40,000 lb is at least severe; wind "
        "55 mph or more is no_travel at any load.",
        "Weather for all checkpoints is fetched in one batched Open-Meteo "
        "request, split only if the provider rejects an over-long URL on "
        "very long routes; if the forecast API is unavailable, the "
        "Open-Meteo ensemble API (same variables and units) is used.",
        "Recommendation avoids no_travel miles first, then severe, then high, "
        "then lower average risk, then shorter duration; a route with any "
        "no-travel miles never beats one with none.",
    ]
    if len(routes) < 3:
        assumptions.append(
            f"OSRM returned {len(routes)} route alternative(s) for this trip; "
            "no further distinct alternatives were available.")
    if forecast_clamped:
        assumptions.append(
            "Some checkpoint ETAs fall beyond the 3-day forecast window; the "
            "nearest available forecast hour was used for those checkpoints.")

    return {
        "origin": origin,
        "destination": destination,
        "departure": _iso_z(departure),
        "load_weight_lb": int(load) if load == int(load) else load,
        "sample_interval_miles": interval,
        "recommended_route_id": recommended["id"],
        "routes": routes,
        "assumptions": assumptions,
    }


def build_heatmap(origin_value: Any, destination_value: Any, hour_offset_value: Any,
                  load_value: Any, now: datetime | None = None) -> dict[str, Any]:
    """Weather-risk grid along the primary route corridor at one valid time.

    Stations every ~25 miles along the first (primary) OSRM route, each
    with perpendicular offsets of -50/-25/0/25/50 miles; station spacing
    widens on very long routes so the grid never exceeds 400 points.
    """
    now = now or datetime.now(UTC)
    origin = resolve_location(origin_value, "origin")
    destination = resolve_location(destination_value, "destination")
    if haversine_miles(origin["lat"], origin["lng"],
                       destination["lat"], destination["lng"]) < 1.0:
        raise ValidationError("Origin and destination must be different places.")
    hour_offset = parse_hour_offset(hour_offset_value)
    load = parse_load(load_value, required=False)
    valid_time = now.replace(minute=0, second=0, microsecond=0) \
        + timedelta(hours=hour_offset)

    raw = fetch_routes(origin, destination)[0]
    line = _RouteLine(raw["coordinates"], raw["distance_miles"])
    max_stations = MAX_HEATMAP_POINTS // len(HEATMAP_OFFSETS_MILES)
    stations = min(max_stations,
                   max(2, math.ceil(raw["distance_miles"] / HEATMAP_SPACING_MILES) + 1))

    grid_points: list[tuple[float, float]] = []
    for i in range(stations):
        mile = raw["distance_miles"] * i / (stations - 1)
        lat, lng, bearing = line.point_at_mile(mile)
        for offset in HEATMAP_OFFSETS_MILES:
            if offset == 0:
                grid_points.append((lat, lng))
            else:
                grid_points.append(
                    destination_point(lat, lng, bearing + 90.0, offset))

    weather = fetch_weather(grid_points)  # one batched call for the grid
    points = []
    for (lat, lng), series in zip(grid_points, weather, strict=True):
        wind, rain, snow = weather_at(series, valid_time)
        level = classify_level(wind, rain, snow, load)
        points.append({
            "lat": round(lat, 5),
            "lng": round(lng, 5),
            "wind_mph": round(wind, 1),
            "rain_in_hr": round(rain, 3),
            "snow_in_hr": round(snow, 3),
            "risk": risk_label(level),
            "risk_score": risk_score(level),
        })
    return {
        "hour_offset": hour_offset,
        "valid_time": _iso_z(valid_time),
        "points": points,
    }
