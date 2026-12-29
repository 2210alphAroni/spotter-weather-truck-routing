# Spotter Full Stack Weather-Aware Truck Routing

Full-stack application that helps a dispatcher choose the safest driving
corridor for a loaded truck. Enter an origin, a destination, a departure
time, and a load weight; the app compares up to three route alternatives,
samples the forecast weather at checkpoints along each route **at the time
the truck is expected to be there**, scores every checkpoint for wind,
rain, and snow risk, and recommends the route with the fewest dangerous
miles. A corridor heatmap shows how forecast risk shifts over the next
48 hours.

- **Live app:** <https://spotter-weather-truck-routing-inky.vercel.app>
- **Live API:** <https://spotter-weather-truck-routing-api-0n1q.onrender.com/api/health/>
  (free tier; the first request after inactivity can take ~50 seconds
  while the instance wakes)

- **Backend:** Django 6.1.4, plain `JsonResponse` views, standard library
  only besides Django and gunicorn. No API keys anywhere.
- **Frontend:** React 18 + Vite + Leaflet (OpenStreetMap tiles).
- **External services (both free, no key):** OSRM public router for route
  alternatives, Open-Meteo for hourly forecasts. Location resolution is
  fully offline, so there is no geocoding call at runtime.
- **External calls per request are minimal by design:** one OSRM call
  (`alternatives=3`) and one batched multi-location Open-Meteo call
  covering every checkpoint of every route. Both are cached with a short
  TTL, so a repeat request makes zero external calls (measured: a cached
  Dallas, TX → Chicago, IL repeat returned in about 0.02 s).

## Requirement checklist

| Requirement (assessment PDF) | Implementation |
| --- | --- |
| Inputs: origin, destination, departure time, load weight | Form in `frontend/src/App.jsx` (origin/destination text, departure `datetime-local` defaulting to one hour from now, load-weight slider + number input 0–80,000 lb, default 35,000 lb) posting to `POST /api/routes/`. Origin/destination accept `"City, ST"` (resolved offline) or `"lat,lng"` inside the USA. Departure must be an ISO-8601 timestamp within the next 48 hours (up to 1 hour in the past is allowed). Load weight is required, 0–80,000 lb. |
| Three route options | One OSRM call with `alternatives=3` (`routing/services.py: fetch_routes`). The provider may return fewer than three distinct alternatives for a corridor; the app then compares what was returned and says so in the response `assumptions` (the verified Dallas → Chicago run returned 2 routes). No fake alternatives are invented. |
| Weather sampled along the route (10 / 25 / 50 mile interval) | Checkpoints every 10, 25 (default), or 50 miles plus the destination checkpoint. Each checkpoint gets an ETA from departure + its share of the route duration, and the forecast hour nearest that ETA is read from one batched Open-Meteo call for all checkpoints of all routes. |
| Risk classification from wind / rain / snow, adjusted for load | Exact thresholds in the table below; a checkpoint's risk is the worst of its three factors, then load escalation applies to wind. `risk_score` is the level normalised to 0–1 (low 0, moderate 0.25, high 0.5, severe 0.75, no_travel 1). |
| Recommend the safest route | Lexicographic, safety-first ordering: fewest `no_travel` miles, then fewest severe miles, then fewest high miles, then lower mile-weighted average risk, then shorter duration. **No-travel dominance:** a route with any no-travel miles never beats a route with none, however much faster or otherwise calmer it is; duration is only the final tie-breaker. |
| Map with routes, checkpoints, risk, ETA, summaries | Leaflet map (`frontend/src/components/MapView.jsx`): every route drawn (selected solid and emphasised, alternatives dashed), coloured by max risk, with A/B origin/destination pins and a risk legend. The selected route's checkpoints are clickable markers; the popup shows mile, ETA, wind, rain, snow, risk label, and risk score. Route cards (`RouteCard.jsx`) show miles, drive time, ETA, a per-risk miles bar, and average/max risk badges; the recommended route is badged. |
| Corridor heatmap with a 0–48 hour slider | Toggle + slider (0–48 h) in the left panel, backed by `GET /api/heatmap/`. Grid stations roughly every 25 miles along the primary route corridor with perpendicular offsets of −50/−25/0/+25/+50 miles (capped at 400 points), scored at the selected forecast hour with the current load weight. The UI shows the valid time and the corridor point count. |
| Deliverables: GitHub repo, hosted app, Loom video | This repository (backend, frontend, Dockerfile, tests, this README, `LOOM_SCRIPT.md`); the hosted frontend and backend URLs and the Loom walkthrough link are supplied with the submission. Deployment steps for both halves are in [Production / hosting](#production--hosting-free-tier) below. |

### Risk thresholds (exact)

Lower bound inclusive, upper bound exclusive, except the severe rain and
snow upper bounds, which are inclusive:

| Factor | Low | Moderate | High | Severe | No travel |
| --- | --- | --- | --- | --- | --- |
| Wind (mph) | < 25 | 25–34 | 35–44 | 45–54 | ≥ 55 |
| Rain (in/hr) | < 0.10 | 0.10–0.25 | 0.25–0.50 | 0.50–1.00 | > 1.00 |
| Snow (in/hr) | < 0.5 | 0.5–1.0 | 1.0–2.0 | 2.0–3.0 | > 3.0 |

Load escalation, applied after the worst-factor level:

- Wind ≥ 55 mph is **no_travel at any load**.
- Wind 45–54 mph with load **over 30,000 lb** is **no_travel**.
- Wind 35–44 mph with load **over 40,000 lb** is **at least severe**.

Each segment between two checkpoints is attributed to the risk at its
starting checkpoint, so the per-risk summary miles (`low_miles` …
`no_travel_miles`) sum exactly to the route distance. The destination
checkpoint counts toward `max_risk` but starts no segment.

## Architecture

```
Browser (React + Vite + Leaflet, OpenStreetMap tiles)
  |  POST /api/routes/          GET /api/heatmap/?...   GET /api/health/
  |  (Vite dev proxy locally; VITE_API_BASE when hosted separately)
  v
Django API (config/ + routing/)
  views.py       thin HTTP layer, one consistent JSON error shape
  services.py    offline city resolution, OSRM client + TTL cache,
                 checkpoint/ETA geometry, batched Open-Meteo client,
                 risk classification, summaries, recommendation
  middleware.py  CORS for the separately hosted frontend (no credentials)
  ratelimit.py   in-memory per-IP rate limit (abuse damping)
  data/cities.csv  16,843 US cities with aliases (GeoNames-derived, CC BY 4.0)
  |
  +--> OSRM public router   one call, alternatives=3, cached 900 s
  +--> Open-Meteo forecast  one batched multi-location call, cached 600 s
```

There is no database dependency: city data loads from CSV into memory
once (`functools.lru_cache`); SQLite is configured only so Django system
checks and tests run without setup. Route geometry is simplified
(Douglas–Peucker, at most 800 points) before it is sent to the browser.

## Local setup

Prerequisites: Python 3.12+ and Node.js 18+ (with npm). Two terminals —
backend first, then frontend.

Backend (terminal 1, from the repository root):

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
DJANGO_DEBUG=1 python manage.py runserver
```

The API is now at <http://127.0.0.1:8000> — check
<http://127.0.0.1:8000/api/health/> returns `{"status": "ok"}`.
`DJANGO_DEBUG=1` is for local development only; with DEBUG off the app
refuses to boot without `DJANGO_SECRET_KEY` (see Production below).

Frontend (terminal 2):

```bash
cd frontend
npm install
npm run dev
```

Open <http://127.0.0.1:5173>. In development the Vite server proxies
`/api` to `http://127.0.0.1:8000` (see `frontend/vite.config.js`), so no
environment variable is needed locally. Click the
**Dallas, TX → Chicago, IL** preset chip, keep the defaults (departure
about one hour from now, 35,000 lb, every 25 miles), and press
**Find safest route**.

Production build of the frontend, if you want to verify it locally:

```bash
cd frontend
npm run build      # outputs frontend/dist/
npm run preview    # optional: serve the built files
```

## API

All errors use one consistent JSON shape; no stack traces or internals
are ever returned:

```json
{"error": "'load_weight_lb' is required (0 to 80000).",
 "code": "validation_error", "status": 400}
```

Codes: `validation_error` / `no_route` / `invalid_json` (400),
`not_found` (404), `method_not_allowed` (405, with an `Allow` header),
`payload_too_large` (413), `rate_limited` (429), `upstream_error` (502,
generic message; details only in the server log), `internal_error` (500).

### `GET /api/health/`

```bash
curl http://127.0.0.1:8000/api/health/
# {"status": "ok"}
```

### `POST /api/routes/`

`departure` must be within the next 48 hours, so generate a fresh
timestamp instead of copying a fixed date:

```bash
DEPARTURE="$(date -u -d '+2 hours' '+%Y-%m-%dT%H:%M:%SZ')"   # Linux
# macOS: DEPARTURE="$(date -u -v+2H '+%Y-%m-%dT%H:%M:%SZ')"

curl -X POST http://127.0.0.1:8000/api/routes/ \
  -H "Content-Type: application/json" \
  -d "{\"origin\": \"Dallas, TX\", \"destination\": \"Chicago, IL\",
       \"departure\": \"$DEPARTURE\", \"load_weight_lb\": 35000,
       \"sample_interval_miles\": 25}"
```

Request fields: `origin`, `destination` (`"City, ST"` or `"lat,lng"`),
`departure` (ISO-8601), `load_weight_lb` (0–80000), and optional
`sample_interval_miles` (10, 25, or 50; default 25).

Response (trimmed; values from the verified live run):

```json
{
  "origin": {"label": "Dallas, TX", "lat": 32.78306, "lng": -96.80667},
  "destination": {"label": "Chicago, IL", "lat": 41.85003, "lng": -87.65005},
  "departure": "2026-12-29T12:00:00Z",
  "load_weight_lb": 35000,
  "sample_interval_miles": 25,
  "recommended_route_id": "route-1",
  "routes": [
    {
      "id": "route-1",
      "distance_miles": 971.27,
      "duration_hours": 17.18,
      "eta": "2026-12-30T05:10:48Z",
      "geometry": [["... simplified [lng, lat] points ..."]],
      "checkpoints": [
        {"mile": 0.0, "lat": 32.78306, "lng": -96.80667,
         "eta": "2026-12-29T12:00:00Z", "wind_mph": 8.4,
         "rain_in_hr": 0.0, "snow_in_hr": 0.0,
         "risk": "low", "risk_score": 0.0}
      ],
      "summary": {"low_miles": 971.27, "moderate_miles": 0.0,
                  "high_miles": 0.0, "severe_miles": 0.0,
                  "no_travel_miles": 0.0, "average_risk": "low",
                  "average_risk_score": 0.0, "max_risk": "low"},
      "recommended": true
    }
  ],
  "assumptions": ["Routes and drive times come from OSRM's driving profile; ..."]
}
```

### `GET /api/heatmap/`

`hour_offset` is a whole number from 0 to 48, counted from the current
hour (UTC); `load_weight_lb` is optional (default 0).

```bash
curl "http://127.0.0.1:8000/api/heatmap/?origin=Dallas,%20TX&destination=Chicago,%20IL&hour_offset=24&load_weight_lb=35000"
```

```json
{
  "hour_offset": 24,
  "valid_time": "2026-12-30T12:00:00Z",
  "points": [
    {"lat": 32.78306, "lng": -96.80667, "wind_mph": 9.1,
     "rain_in_hr": 0.0, "snow_in_hr": 0.0, "risk": "low", "risk_score": 0.0}
  ]
}
```

## Verified live behaviour

Run against the real OSRM and Open-Meteo services (Dallas, TX →
Chicago, IL, 35,000 lb, 25-mile interval):

| Result | Value |
| --- | --- |
| Routes returned | 2 (OSRM offered 2 distinct alternatives) |
| Recommended route | 971.27 mi, 17.18 h, 40 checkpoints |
| Alternative route | 922.29 mi, 17.23 h, 38 checkpoints |
| Risk on both routes | All checkpoints low on the day tested |
| Why the longer route won | Dangerous miles and average risk tied, so the shorter duration (17.18 h vs 17.23 h) decided |
| Heatmap | 200 corridor points for this trip |
| Cached repeat request | About 0.02 s, zero external calls |

Backend: **32 tests pass** (`python manage.py test`). Frontend:
`npm run build` passes.

## Tests

```bash
source .venv/bin/activate
python manage.py test
```

32 tests, no network needed (OSRM and Open-Meteo are mocked): risk
threshold boundaries including the inclusive severe rain/snow bounds,
load escalation, recommendation ordering and no-travel dominance,
summary mile accounting, input validation, the routes/heatmap API
shapes, upstream failure handling, the consistent error format, rate
limiting, and CORS. Code is linted clean with ruff (`ruff check .`,
config in `pyproject.toml`). The frontend has no automated test suite;
it is verified by `npm run build` and by exercising the hosted app.
See [TESTING.md](TESTING.md) for repeatable live smoke tests and the
latest verification results against the hosted deployment.

## Production / hosting (free tier)

Deploy the backend first, then the frontend, then point the backend's
CORS setting at the frontend origin. No paid plan and no API key are
required at any step. Free-tier instances sleep when idle, so the first
request after a quiet period can take noticeably longer while the
instance wakes; that is a property of the free host, not of the app.

### Backend — Docker/gunicorn on a Render/Railway-style host

The repository root already contains a production `Dockerfile`
(python:3.12-slim, non-root user, gunicorn, health check against
`/api/health/`) and a `docker-compose.yml` for a local production-style
run. On the host:

1. Create a new **Web Service** (Render) or **Service** (Railway) from
   this GitHub repository, runtime **Docker**, root directory = the
   repository root (the folder containing `Dockerfile`). On Render,
   the committed `render.yaml` Blueprint pre-fills the service, health
   check, and non-secret environment variables.
2. No start command needs to be set: the Dockerfile binds gunicorn to
   the host-injected `$PORT` (falling back to 8000 for local
   Docker/compose use).
3. Set the health-check path to `/api/health/`.
4. Set the environment variables from the table below. In particular
   `DJANGO_ALLOWED_HOSTS` must contain the backend's own hostname
   (for example `your-service.onrender.com` or the Railway domain),
   or Django will reject every request with 400.
5. Deploy, then verify `https://<backend-host>/api/health/` returns
   `{"status": "ok"}` before continuing.

Generate the secret key locally and paste it into the host's environment
settings — never commit it:

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

| Variable | Purpose | Value / default |
| --- | --- | --- |
| `DJANGO_DEBUG` | Debug mode; never on in production | `0` |
| `DJANGO_SECRET_KEY` | Required when DEBUG is off; boot fails without it | generated, see above |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames Django will serve | backend hostname, e.g. `your-service.onrender.com` (default `localhost,127.0.0.1`) |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Comma-separated trusted origins | `https://<backend-host>` |
| `CORS_ALLOWED_ORIGINS` | Browser origins allowed to call the API | frontend origin, e.g. `https://your-app.vercel.app` (default `*` for the open demo; restrict it once the frontend URL is known) |
| `DJANGO_SECURE_SSL_REDIRECT` | Redirect HTTP → HTTPS behind the host's TLS proxy | `1` |
| `DJANGO_SECURE_HSTS_SECONDS` | HSTS max-age behind TLS | `31536000` (default `0`) |
| `DJANGO_SECURE_HSTS_PRELOAD` | HSTS preload flag | `1` (default `0`) |
| `DJANGO_SECURE_COOKIES` | Secure session/CSRF cookies | `1` (defaults on when DEBUG is off) |
| `DJANGO_TRUST_PROXY_SSL_HEADER` | Trust `X-Forwarded-Proto` from the host proxy | `1` |
| `DJANGO_LOG_LEVEL` | Log level for the `routing` logger | `INFO` |
| `RATE_LIMIT_PER_MINUTE` | Per-IP limit on `/api/routes/` + `/api/heatmap/` (0 = off) | `60` |
| `ROUTE_CACHE_TTL_SECONDS` | OSRM alternatives cache lifetime | `900` |
| `WEATHER_CACHE_TTL_SECONDS` | Open-Meteo forecast cache lifetime | `600` |

Local production-style check with Docker, if Docker is available:

```bash
export DJANGO_SECRET_KEY="$(python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())")"
docker compose up --build   # http://127.0.0.1:8000/api/health/
```

Or directly with gunicorn, without Docker:

```bash
pip install -r requirements.txt
DJANGO_DEBUG=0 DJANGO_SECRET_KEY=... DJANGO_ALLOWED_HOSTS=api.example.com \
  gunicorn config.wsgi:application --bind 0.0.0.0:8000 \
  --workers 2 --threads 4 --timeout 60
```

### Frontend — Vercel or Netlify

The frontend is a static Vite build that calls the backend from the
browser, so it needs the backend URL at **build time**:

| Setting | Vercel | Netlify |
| --- | --- | --- |
| Root / base directory | `frontend` | `frontend` |
| Build command | `npm run build` | `npm run build` |
| Output / publish directory | `dist` | `dist` |
| Environment variable | `VITE_API_BASE=https://<backend-host>` | `VITE_API_BASE=https://<backend-host>` |

Steps:

1. Import this GitHub repository into Vercel or Netlify and apply the
   settings above (no trailing slash needed on `VITE_API_BASE`; the
   code strips one if present).
2. Deploy and open the hosted frontend. Run the Dallas, TX → Chicago, IL
   preset end to end to confirm the browser can reach the backend.
3. Back on the backend host, set
   `CORS_ALLOWED_ORIGINS=https://<frontend-host>` (the exact frontend
   origin, no path) and redeploy/restart the backend, then re-run the
   preset once to confirm everything still works with CORS restricted.
4. If `VITE_API_BASE` ever changes, redeploy the frontend — Vite bakes
   it into the build, so changing the variable alone is not enough.

No SPA rewrite rule is required (single page, no client-side routes),
and no secret belongs in the frontend environment: `VITE_API_BASE` is a
public URL.

### After deploying — verification checklist

- `GET https://<backend-host>/api/health/` → `{"status": "ok"}`
- Hosted frontend loads, the Dallas → Chicago preset returns route
  cards, the map draws routes and checkpoints, a checkpoint popup opens.
- Heatmap toggle on: corridor points appear; dragging the slider to
  +24 h and +48 h updates the valid time and the points.
- `python manage.py check --deploy` with the production environment
  above reports no issues (without the TLS settings it reports exactly
  the two expected warnings, HSTS and SSL redirect).

## Security notes

- **No authentication, deliberately.** The brief requires an open demo;
  the API is read-only computation — it reads no cookies, changes no
  state, and stores nothing — so there is no CSRF or session surface on
  the two API endpoints (CSRF middleware stays enabled for everything
  else, and only these public views are exempt). With private data,
  put auth/API keys at the gateway; that is a production consideration,
  not something to add against the brief.
- **CORS without credentials.** The separately hosted frontend calls the
  API cross-origin; `routing/middleware.py` echoes only configured
  origins (`CORS_ALLOWED_ORIGINS`, restrict it in production) and never
  sends `Access-Control-Allow-Credentials`.
- **Input validation everywhere:** strict `"City, ST"` / `"lat,lng"`
  parsing with USA bounds, 100-character location cap, departure window
  check, load 0–80,000 lb, interval restricted to 10/25/50, heatmap
  offset 0–48, 16 KiB request-body cap (413), method restrictions
  (405), JSON-only bodies. There is no SQL, shell, or template
  injection surface; map popup values are HTML-escaped in the frontend.
- **No information leakage:** one consistent error shape, DEBUG off by
  default, upstream failures return a generic 502, and upstream URLs
  (which contain coordinates) and response bodies are never logged —
  only the service name and HTTP status.
- **Headers and host validation:** `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, secure +
  HttpOnly cookies when DEBUG is off, env-driven `ALLOWED_HOSTS` /
  `CSRF_TRUSTED_ORIGINS` (never `*` by default), optional HSTS and SSL
  redirect behind a TLS proxy.
- **Rate limiting:** `/api/routes/` and `/api/heatmap/` share a per-IP
  limit (`RATE_LIMIT_PER_MINUTE`, default 60; 429 beyond that).
  `X-Forwarded-For` is not trusted, since it is spoofable without a
  known proxy. The limiter is in-memory and per process (see
  Limitations).
- **Secrets and dependencies:** no secrets in the repo;
  `DJANGO_SECRET_KEY` must come from the environment when DEBUG is off
  and the app refuses to boot without it. Dependencies are pinned
  (`Django==6.1.4`, `gunicorn==27.0.1`; frontend versions locked in
  `frontend/package-lock.json`). The container runs as a non-root user;
  compose adds a read-only filesystem, `cap_drop: ALL`, and
  `no-new-privileges`.
- **Upstream calls** go only to the two fixed HTTPS endpoints (OSRM,
  Open-Meteo) with a timeout and a response-size cap; user input never
  becomes part of the upstream host or path beyond validated
  coordinates.

## Honest limitations

- **OSRM uses its driving (car) profile.** Truck-specific restrictions —
  height, weight limits, hazmat, truck-prohibited roads — are not
  modelled, and drive times are car-profile estimates. For production
  truck routing, self-host OSRM with a truck profile or swap in a
  commercial truck router behind `fetch_routes()` in
  `routing/services.py`; it is the single routing seam.
- **City-centroid geocoding.** `"City, ST"` resolves offline to the
  city's centroid from the GeoNames-derived dataset, not to a street
  address or depot gate. Pass `"lat,lng"` for an exact start/finish.
  Places smaller than the dataset covers will not resolve and return a
  clear 400 instead of a guess.
- **Forecast window and resolution.** Departure must be within 48 hours;
  weather is hourly, and each checkpoint reads the forecast hour nearest
  its ETA. Checkpoint ETAs assume steady progress over the OSRM
  duration (no rest breaks, fuel stops, or traffic). On very long trips
  the last checkpoints can fall beyond the 3-day forecast window; the
  nearest available hour is then used and the response says so in
  `assumptions`. Forecasts are estimates — always confirm conditions
  and restrictions before dispatch.
- **Alternatives are whatever OSRM offers.** Asking for three does not
  guarantee three distinct corridors; some trips return one or two, and
  the app reports that rather than inventing routes.
- **Per-process cache and rate limit.** The OSRM/Open-Meteo TTL caches
  and the per-IP rate limiter live in each worker's memory: they reset
  on restart and are not shared across workers or instances. That is
  fine for this scale (and keeps repeat requests at zero external
  calls); for exact cross-instance limits, move both to Redis or the
  reverse proxy. The app is otherwise stateless and scales
  horizontally behind a load balancer.
- **Open-Meteo batch size.** All checkpoints are fetched in one batched
  multi-location request; only if the provider rejects the URL as too
  long (HTTP 414, possible on coast-to-coast routes at a 10-mile
  interval) is the batch split in half and retried, so very long routes
  still succeed instead of failing.
- **Heatmap follows the primary route corridor.** The grid is built
  around the first (primary) OSRM route, not around whichever
  alternative is selected on the map, and its valid time is counted
  from the current hour, not from the chosen departure time. Station
  spacing widens on very long routes so the grid never exceeds 400
  points. It is a corridor overview, not a substitute for the
  per-checkpoint scoring.
- **Free public upstreams.** The OSRM demo server and Open-Meteo free
  tier are rate-limited and carry no uptime guarantee; caching keeps
  usage low. If the Open-Meteo forecast API fails (for example HTTP
  429 when the free daily quota for the server's egress IP is
  exhausted), the same batched request falls back to the Open-Meteo
  ensemble API on its separate quota — its control run carries the
  same hourly variables and units, so parsing and risk rules are
  unchanged — and then to the last cached series for the same points.
  If no weather source is available, the request surfaces as a
  generic 502 with a retry message rather than wrong data; weather
  is never fabricated.
- **Docker image not build-verified on the development machine** (no
  Docker available there). The `Dockerfile` and `docker-compose.yml`
  follow the same pattern as the verified local gunicorn run, and the
  first hosted deploy is the build check — verify `/api/health/` right
  after deploying, as listed in the checklist above.
- **Map rendering caps:** route geometry is simplified to at most 800
  points and at most 160 checkpoint markers are drawn for the selected
  route, so very long corridors stay responsive; the API response
  itself always carries every checkpoint.

## Project structure

```
config/            Django project settings and root URLs
routing/
  services.py      offline city resolution, OSRM + Open-Meteo clients and
                   caches, checkpoint geometry, risk model, recommendation
  views.py         /api/routes/, /api/heatmap/, /api/health/, JSON errors
  middleware.py    CORS for the separately hosted frontend
  ratelimit.py     in-memory per-IP rate limiter (see Security)
  tests.py         32 tests (risk, recommendation, API, errors, security)
data/
  cities.csv       16,843 US cities for offline resolution (derived)
frontend/
  src/App.jsx      page layout, form, presets, heatmap controls
  src/api.js       API client (VITE_API_BASE, dev proxy fallback)
  src/risk.js      risk labels/colours and formatting helpers
  src/components/  MapView (Leaflet), RouteCard, icons
Dockerfile / docker-compose.yml   production-style container run
.env.example       documented environment variables
LOOM_SCRIPT.md     walkthrough script for the demo video
```

## Tech choices

- **Django 6.1.4** (latest stable), plain `JsonResponse` views — no DRF,
  because three endpoints do not need a framework on top of a framework.
- **Standard library only** besides Django and gunicorn (`urllib` for
  the two upstream calls). Both dependencies are pinned.
- **React + Vite + Leaflet** for a small, fast frontend; OpenStreetMap
  tiles, no map API key. Dark and light themes, responsive layout.
- **Offline city data** (GeoNames cities1000, CC BY 4.0) removes a
  geocoding dependency and keeps every request to at most two external
  calls — usually zero, once cached.
