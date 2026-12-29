"""Tests for risk rules, validation, and the API with mocked upstreams.

OSRM and Open-Meteo are mocked at ``services._get_json`` so the suite
runs offline and can assert exactly one call to each upstream.
"""

import json
import math
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.test import Client, SimpleTestCase, override_settings

from . import ratelimit, services
from .services import (
    UpstreamError,
    ValidationError,
    classify_level,
    haversine_miles,
    parse_departure,
    rain_level,
    recommendation_key,
    resolve_location,
    simplify_geometry,
    snow_level,
    summarize,
    weather_at,
    wind_level,
)


class RiskBoundaryTests(SimpleTestCase):
    def test_wind_boundaries(self):
        cases = [(0, 0), (24.9, 0), (25, 1), (34.9, 1), (35, 2), (44.9, 2),
                 (45, 3), (54.9, 3), (55, 4), (80, 4)]
        for wind, expected in cases:
            with self.subTest(wind=wind):
                self.assertEqual(wind_level(wind), expected)

    def test_rain_boundaries(self):
        # Severe upper bound inclusive: 1.00 is severe, above is no_travel.
        cases = [(0, 0), (0.099, 0), (0.10, 1), (0.249, 1), (0.25, 2),
                 (0.499, 2), (0.50, 3), (1.00, 3), (1.001, 4), (2.5, 4)]
        for rain, expected in cases:
            with self.subTest(rain=rain):
                self.assertEqual(rain_level(rain), expected)

    def test_snow_boundaries(self):
        # Severe upper bound inclusive: 3.0 is severe, above is no_travel.
        cases = [(0, 0), (0.49, 0), (0.5, 1), (0.99, 1), (1.0, 2),
                 (1.99, 2), (2.0, 3), (3.0, 3), (3.01, 4), (6, 4)]
        for snow, expected in cases:
            with self.subTest(snow=snow):
                self.assertEqual(snow_level(snow), expected)

    def test_checkpoint_is_worst_factor(self):
        self.assertEqual(classify_level(10, 0.3, 0, 0), 2)     # rain high
        self.assertEqual(classify_level(10, 0, 2.5, 0), 3)     # snow severe
        self.assertEqual(classify_level(50, 0, 0, 0), 3)       # wind severe
        self.assertEqual(classify_level(10, 0, 0, 0), 0)

    def test_load_escalation(self):
        self.assertEqual(classify_level(55, 0, 0, 0), 4)        # any load
        self.assertEqual(classify_level(54.9, 0, 0, 30_000), 3)  # not over
        self.assertEqual(classify_level(54.9, 0, 0, 30_001), 4)
        self.assertEqual(classify_level(45, 0, 0, 35_000), 4)
        self.assertEqual(classify_level(44.9, 0, 0, 40_000), 2)  # not over
        self.assertEqual(classify_level(44.9, 0, 0, 40_001), 3)  # at least severe
        self.assertEqual(classify_level(35, 0, 0, 45_000), 3)
        self.assertEqual(classify_level(34.9, 0, 0, 80_000), 1)  # no escalation
        # Escalation never downgrades a worse rain/snow risk.
        self.assertEqual(classify_level(35, 2.0, 0, 50_000), 4)


class RecommendationTests(SimpleTestCase):
    @staticmethod
    def route(no_travel=0, severe=0, high=0, average=0.0, duration=10.0):
        return {
            "summary": {"no_travel_miles": no_travel, "severe_miles": severe,
                        "high_miles": high, "average_risk_score": average},
            "duration_hours": duration,
        }

    def test_no_travel_miles_dominate_everything(self):
        dangerous_but_fast = self.route(no_travel=1, average=0.0, duration=5)
        safe_but_slow = self.route(no_travel=0, severe=200, average=0.9, duration=20)
        best = min([dangerous_but_fast, safe_but_slow], key=recommendation_key)
        self.assertIs(best, safe_but_slow)

    def test_ordering_tie_breakers(self):
        routes = [
            self.route(severe=10, duration=5),
            self.route(severe=0, high=50, duration=5),
            self.route(severe=0, high=10, average=0.5, duration=5),
            self.route(severe=0, high=10, average=0.2, duration=9),
            self.route(severe=0, high=10, average=0.2, duration=7),
        ]
        ranked = sorted(routes, key=recommendation_key)
        self.assertEqual(ranked, [routes[4], routes[3], routes[2], routes[1], routes[0]])


class SummaryTests(SimpleTestCase):
    def test_segment_miles_attributed_to_start_checkpoint(self):
        checkpoints = [
            {"mile": 0.0, "level": 0},
            {"mile": 25.0, "level": 1},
            {"mile": 50.0, "level": 4},
            {"mile": 75.0, "level": 2},  # destination: max only, no segment
        ]
        summary = summarize(checkpoints, 75.0)
        self.assertEqual(summary["low_miles"], 25.0)
        self.assertEqual(summary["moderate_miles"], 25.0)
        self.assertEqual(summary["high_miles"], 0.0)
        self.assertEqual(summary["severe_miles"], 0.0)
        self.assertEqual(summary["no_travel_miles"], 25.0)
        total = sum(summary[f"{label}_miles"] for label in services.RISK_LEVELS)
        self.assertAlmostEqual(total, 75.0)
        # Weighted level (0*25 + 1*25 + 4*25) / 75 = 1.667 -> score 0.417, label high.
        self.assertAlmostEqual(summary["average_risk_score"], 0.417, places=3)
        self.assertEqual(summary["average_risk"], "high")
        self.assertEqual(summary["max_risk"], "no_travel")


class ValidationUnitTests(SimpleTestCase):
    def test_resolve_city_and_coordinates(self):
        dallas = resolve_location("Dallas, TX", "origin")
        self.assertEqual(dallas["label"], "Dallas, TX")
        self.assertAlmostEqual(dallas["lat"], 32.78, delta=0.1)
        coords = resolve_location("32.7767,-96.7970", "origin")
        self.assertAlmostEqual(coords["lng"], -96.797, places=3)

    def test_resolve_rejects_bad_input(self):
        for value in [None, "", "Dallas", "Dallas, Texas", "Nowhere, ZZ",
                      "51.5,-0.12", "10,-100", 42]:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                resolve_location(value, "origin")

    def test_departure_window(self):
        now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
        self.assertEqual(parse_departure("2026-12-31T12:00:00Z", now),
                         now + timedelta(hours=48))
        self.assertEqual(parse_departure("2026-12-29T11:00:00Z", now),
                         now - timedelta(hours=1))
        # Offset timestamps are converted to UTC.
        self.assertEqual(parse_departure("2026-12-29T20:00:00+06:00", now),
                         datetime(2026, 12, 29, 14, 0, tzinfo=UTC))
        for value in ["2026-12-31T12:00:01Z", "2026-12-29T10:59:59Z",
                      "not-a-date", "", None, 123]:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                parse_departure(value, now)

    def test_weather_at_picks_nearest_hour(self):
        base = datetime(2026, 12, 30, tzinfo=UTC)
        series = {"times": [base + timedelta(hours=i) for i in range(3)],
                  "wind_mph": [10.0, 20.0, 30.0],
                  "rain_in_hr": [0.0, 0.1, 0.2],
                  "snow_in_hr": [0.0, 0.0, 0.0]}
        self.assertEqual(weather_at(series, base + timedelta(minutes=29))[0], 10.0)
        self.assertEqual(weather_at(series, base + timedelta(minutes=31))[0], 20.0)
        self.assertEqual(weather_at(series, base + timedelta(hours=9))[0], 30.0)

    def test_simplify_geometry_caps_points_and_keeps_endpoints(self):
        coords = [(-100 + i * 0.01, 35 + math.sin(i / 50)) for i in range(5000)]
        simplified = simplify_geometry(coords)
        self.assertLessEqual(len(simplified), 800)
        self.assertEqual(simplified[0], [round(coords[0][0], 5), round(coords[0][1], 5)])
        self.assertEqual(simplified[-1], [round(coords[-1][0], 5), round(coords[-1][1], 5)])


# ---------------------------------------------------------------------------
# Mocked upstreams
# ---------------------------------------------------------------------------

def fake_osrm(route_count=3):
    routes = []
    for index in range(route_count):
        coords = []
        for i in range(61):
            t = i / 60
            lng = -96.797 + (-87.650 + 96.797) * t + math.sin(t * math.pi) * index * 0.8
            lat = 32.776 + (41.850 - 32.776) * t
            coords.append([lng, lat])
        routes.append({
            "distance": (925 + index * 35) * 1609.344,
            "duration": (14 + index) * 3600,
            "geometry": {"type": "LineString", "coordinates": coords},
        })
    return {"code": "Ok", "routes": routes}


def fake_weather(url, wind=10.0, rain_mm=2.54, snow_cm=1.27):
    params = parse_qs(urlparse(url).query)
    count = len(params["latitude"][0].split(","))
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    entry = {"hourly": {
        "time": [(start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M")
                 for i in range(72)],
        "wind_speed_10m": [wind] * 72,
        "rain": [rain_mm] * 72,
        "snowfall": [snow_cm] * 72,
    }}
    return entry if count == 1 else [dict(entry) for _ in range(count)]


class MockedUpstreamMixin:
    route_count = 3
    wind = 10.0
    rain_mm = 2.54
    snow_cm = 1.27

    def setUp(self):
        super().setUp()
        services.clear_caches()
        ratelimit.reset()
        self.client = Client()
        self.upstream_urls = []

        def fake_get_json(url, service):
            self.upstream_urls.append(url)
            if "router.project-osrm.org" in url:
                return fake_osrm(self.route_count)
            return fake_weather(url, self.wind, self.rain_mm, self.snow_cm)

        patcher = patch.object(services, "_get_json", side_effect=fake_get_json)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(services.clear_caches)
        self.addCleanup(ratelimit.reset)

    @staticmethod
    def payload(**overrides):
        departure = datetime.now(UTC) + timedelta(hours=3)
        body = {
            "origin": "Dallas, TX",
            "destination": "Chicago, IL",
            "departure": departure.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "load_weight_lb": 35000,
            "sample_interval_miles": 25,
        }
        body.update(overrides)
        return body

    def post_routes(self, **overrides):
        return self.client.post("/api/routes/", data=json.dumps(self.payload(**overrides)),
                                content_type="application/json")


class RoutesApiTests(MockedUpstreamMixin, SimpleTestCase):
    def test_health(self):
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_routes_response_shape_and_single_upstream_calls(self):
        response = self.post_routes()
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["origin"]["label"], "Dallas, TX")
        self.assertEqual(data["destination"]["label"], "Chicago, IL")
        self.assertEqual(data["load_weight_lb"], 35000)
        self.assertEqual(data["sample_interval_miles"], 25)
        self.assertEqual(len(data["routes"]), 3)
        self.assertIsInstance(data["assumptions"], list)
        self.assertTrue(data["assumptions"])

        recommended = [r for r in data["routes"] if r["recommended"]]
        self.assertEqual(len(recommended), 1)
        self.assertEqual(data["recommended_route_id"], recommended[0]["id"])

        for route in data["routes"]:
            self.assertLessEqual(len(route["geometry"]), 800)
            self.assertGreater(len(route["geometry"]), 1)
            checkpoints = route["checkpoints"]
            self.assertEqual(checkpoints[0]["mile"], 0)
            self.assertAlmostEqual(checkpoints[-1]["mile"],
                                   route["distance_miles"], delta=0.01)
            self.assertEqual(checkpoints[-1]["eta"], route["eta"])
            # rain 2.54mm -> 0.1in, snow 1.27cm -> 0.5in: both moderate.
            for cp in checkpoints:
                self.assertEqual(cp["wind_mph"], 10.0)
                self.assertAlmostEqual(cp["rain_in_hr"], 0.1, places=3)
                self.assertAlmostEqual(cp["snow_in_hr"], 0.5, places=3)
                self.assertEqual(cp["risk"], "moderate")
                self.assertEqual(cp["risk_score"], 0.25)
            summary = route["summary"]
            total = sum(summary[f"{label}_miles"] for label in services.RISK_LEVELS)
            self.assertAlmostEqual(total, route["distance_miles"], delta=0.01)
            self.assertEqual(summary["average_risk"], "moderate")
            self.assertEqual(summary["max_risk"], "moderate")

        osrm_urls = [u for u in self.upstream_urls if "osrm" in u]
        weather_urls = [u for u in self.upstream_urls if "open-meteo" in u]
        self.assertEqual(len(osrm_urls), 1)
        self.assertIn("alternatives=3", osrm_urls[0])
        self.assertEqual(len(weather_urls), 1)
        for fragment in ("hourly=wind_speed_10m,rain,snowfall",
                         "wind_speed_unit=mph", "timezone=UTC", "forecast_days=3"):
            self.assertIn(fragment, weather_urls[0])

    def test_repeat_request_uses_cache(self):
        self.assertEqual(self.post_routes().status_code, 200)
        self.assertEqual(self.post_routes().status_code, 200)
        self.assertEqual(len(self.upstream_urls), 2)  # 1 OSRM + 1 weather total

    def test_fewer_alternatives_noted_in_assumptions(self):
        self.route_count = 1
        data = self.post_routes().json()
        self.assertEqual(len(data["routes"]), 1)
        self.assertTrue(any("1 route alternative" in note
                            for note in data["assumptions"]))

    def test_default_interval_and_coordinate_input(self):
        body = self.payload(origin="32.7767,-96.7970")
        del body["sample_interval_miles"]
        response = self.client.post("/api/routes/", data=json.dumps(body),
                                    content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sample_interval_miles"], 25)

    def test_validation_errors(self):
        past = (datetime.now(UTC) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        future = (datetime.now(UTC) + timedelta(hours=49)).strftime("%Y-%m-%dT%H:%M:%SZ")
        bad_payloads = [
            {"origin": ""}, {"origin": "Nowhere, ZZ"}, {"destination": "Dallas, TX"},
            {"departure": past}, {"departure": future}, {"departure": "tomorrow"},
            {"load_weight_lb": -1}, {"load_weight_lb": 80001},
            {"load_weight_lb": "heavy"}, {"load_weight_lb": None},
            {"sample_interval_miles": 15}, {"sample_interval_miles": 0},
        ]
        for overrides in bad_payloads:
            with self.subTest(overrides=overrides):
                response = self.post_routes(**overrides)
                self.assertEqual(response.status_code, 400)
                body = response.json()
                self.assertEqual(set(body), {"error", "code", "status"})
                self.assertEqual(body["status"], 400)
        self.assertEqual(self.upstream_urls, [])  # rejected before any upstream call

    def test_method_restriction_and_error_shape(self):
        response = self.client.get("/api/routes/")
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.json()["code"], "method_not_allowed")
        self.assertEqual(response["Allow"], "POST")
        response = self.client.post("/api/heatmap/", data="{}",
                                    content_type="application/json")
        self.assertEqual(response.status_code, 405)

    def test_malformed_and_oversized_body(self):
        response = self.client.post("/api/routes/", data="{nope",
                                    content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "invalid_json")
        response = self.client.post("/api/routes/", data="x" * (17 * 1024),
                                    content_type="application/json")
        self.assertEqual(response.status_code, 413)

    def test_unknown_path_is_json_404(self):
        response = self.client.get("/api/nope/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "not_found")


class UpstreamFailureTests(SimpleTestCase):
    def setUp(self):
        services.clear_caches()
        ratelimit.reset()
        self.client = Client()
        self.addCleanup(services.clear_caches)
        self.addCleanup(ratelimit.reset)

    def _post(self):
        departure = (datetime.now(UTC) + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return self.client.post("/api/routes/", data=json.dumps({
            "origin": "Dallas, TX", "destination": "Chicago, IL",
            "departure": departure, "load_weight_lb": 1000,
        }), content_type="application/json")

    def test_upstream_failure_is_generic_502(self):
        with patch.object(services, "_get_json",
                          side_effect=UpstreamError(status=503)):
            response = self._post()
        self.assertEqual(response.status_code, 502)
        body = response.json()
        self.assertEqual(body["code"], "upstream_error")
        self.assertNotIn("503", body["error"])
        self.assertNotIn("OSRM", body["error"])

    def test_weather_batch_splits_only_on_414(self):
        calls = []

        def fake_get_json(url, service):
            calls.append(url)
            count = len(parse_qs(urlparse(url).query)["latitude"][0].split(","))
            if count > 2:  # simulate provider URL-length rejection
                raise UpstreamError(status=414)
            return fake_weather(url)

        points = [(32.0 + i, -96.0 - i) for i in range(4)]
        with patch.object(services, "_get_json", side_effect=fake_get_json):
            series = services.fetch_weather(points)
        self.assertEqual(len(series), 4)
        self.assertGreater(len(calls), 1)

    def test_weather_falls_back_to_ensemble_on_429(self):
        calls = []

        def fake_get_json(url, service):
            calls.append(url)
            if "router.project-osrm.org" in url:
                return fake_osrm(2)
            if "ensemble-api.open-meteo.com" in url:
                return fake_weather(url)
            raise UpstreamError(status=429)  # forecast quota exhausted

        with patch.object(services, "_get_json", side_effect=fake_get_json):
            response = self._post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["routes"]), 2)
        ensemble_urls = [u for u in calls if "ensemble-api" in u]
        self.assertEqual(len(ensemble_urls), 1)
        self.assertIn("models=gfs_seamless", ensemble_urls[0])

    def test_weather_both_sources_fail_is_honest_502(self):
        def fake_get_json(url, service):
            if "router.project-osrm.org" in url:
                return fake_osrm(2)
            raise UpstreamError(status=429)

        with patch.object(services, "_get_json", side_effect=fake_get_json):
            response = self._post()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["code"], "upstream_error")

    def test_stale_cached_weather_served_during_outage(self):
        points = [(32.0, -96.0), (41.0, -87.0)]
        with patch.object(services, "_get_json",
                          side_effect=lambda url, service: fake_weather(url)):
            first = services.fetch_weather(points)
        # Expire the entry, then both weather sources fail.
        key = tuple(sorted({(round(lat, 3), round(lng, 3))
                            for lat, lng in points}))
        with services._weather_cache._lock:
            _expiry, value = services._weather_cache._entries[key]
            services._weather_cache._entries[key] = (0.0, value)
        with patch.object(services, "_get_json",
                          side_effect=UpstreamError(status=429)):
            second = services.fetch_weather(points)
        self.assertEqual(second, first)

    def test_no_route_is_400(self):
        with patch.object(services, "_get_json",
                          return_value={"code": "NoRoute", "routes": []}):
            response = self._post()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "no_route")


class HeatmapApiTests(MockedUpstreamMixin, SimpleTestCase):
    wind = 50.0  # severe; with load >30k escalates to no_travel
    rain_mm = 0.0
    snow_cm = 0.0

    def test_heatmap_grid_and_load_escalation(self):
        response = self.client.get("/api/heatmap/", {
            "origin": "Dallas, TX", "destination": "Chicago, IL",
            "hour_offset": "6", "load_weight_lb": "35000",
        })
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["hour_offset"], 6)
        valid = datetime.strptime(data["valid_time"], "%Y-%m-%dT%H:%M:%SZ")
        expected = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) \
            + timedelta(hours=6)
        self.assertLessEqual(abs((valid.replace(tzinfo=UTC) - expected).total_seconds()),
                             3600)
        points = data["points"]
        self.assertLessEqual(len(points), 400)
        self.assertEqual(len(points) % 5, 0)
        # First station: offsets -50,-25,0,25,50 around the route point.
        centre = points[2]
        for point, offset in zip(points[:5], (50, 25, 0, 25, 50), strict=True):
            distance = haversine_miles(centre["lat"], centre["lng"],
                                       point["lat"], point["lng"])
            self.assertAlmostEqual(distance, offset, delta=1.5)
        for point in points:
            self.assertEqual(point["risk"], "no_travel")  # 50mph + 35k load
            self.assertEqual(point["risk_score"], 1.0)
        weather_urls = [u for u in self.upstream_urls if "open-meteo" in u]
        self.assertEqual(len(weather_urls), 1)

    def test_heatmap_defaults_and_validation(self):
        response = self.client.get("/api/heatmap/", {
            "origin": "Dallas, TX", "destination": "Chicago, IL"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["hour_offset"], 0)
        # Default load 0: 50 mph stays severe.
        self.assertEqual(response.json()["points"][0]["risk"], "severe")

        for params in ({"hour_offset": "49"}, {"hour_offset": "-1"},
                       {"hour_offset": "1.5"}, {"load_weight_lb": "90000"},
                       {"origin": ""}):
            query = {"origin": "Dallas, TX", "destination": "Chicago, IL", **params}
            with self.subTest(params=params):
                response = self.client.get("/api/heatmap/", query)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["status"], 400)


@override_settings(RATE_LIMIT_PER_MINUTE=2)
class RateLimitTests(MockedUpstreamMixin, SimpleTestCase):
    def test_routes_and_heatmap_share_limit(self):
        params = {"origin": "Dallas, TX", "destination": "Chicago, IL"}
        self.assertEqual(self.client.get("/api/heatmap/", params).status_code, 200)
        self.assertEqual(self.post_routes().status_code, 200)
        response = self.client.get("/api/heatmap/", params)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()["code"], "rate_limited")
        # Health is never rate limited.
        self.assertEqual(self.client.get("/api/health/").status_code, 200)


class CorsTests(SimpleTestCase):
    def test_preflight_and_simple_request(self):
        client = Client()
        response = client.options(
            "/api/routes/", HTTP_ORIGIN="http://localhost:5173",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response["Access-Control-Allow-Origin"], "*")
        response = client.get("/api/health/", HTTP_ORIGIN="http://localhost:5173")
        self.assertEqual(response["Access-Control-Allow-Origin"], "*")
