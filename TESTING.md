# Testing

How to verify this project: automated tests, a local run, and smoke
tests against the live deployment. No credentials, passwords, or API
keys are needed for any step — routing uses the free OSRM public
service and weather uses the free Open-Meteo forecast API.

Live deployment:

- Frontend: <https://spotter-weather-truck-routing-inky.vercel.app>
- Backend API: <https://spotter-weather-truck-routing-api-0n1q.onrender.com>

> **Free-tier note:** the backend runs on a free instance that sleeps
> when idle. The first request after a quiet period can take up to
> ~50 seconds while it wakes; after that, responses are fast. If a
> first call seems to hang, wait and retry once.

## 1. Automated tests (backend)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py test
```

Expected: **32 tests, all passing**, no network needed (OSRM and
Open-Meteo are mocked). Coverage: risk-threshold boundaries (including
the inclusive severe rain/snow bounds), load-weight escalation rules,
recommendation ordering and no-travel dominance, summary mile
accounting, input validation, routes/heatmap API shapes, upstream
failure handling (including the ensemble-API weather fallback when
the forecast API returns 429, stale-cache serving during an outage,
and an honest 502 when both weather sources fail), the consistent
error format, rate limiting, and CORS.

Lint (optional):

```bash
ruff check .
```

Expected: no findings.

## 2. Frontend build

```bash
cd frontend
npm install
npm run build
```

Expected: build succeeds (JS bundle ~315 kB, ~97 kB gzipped). The
frontend has no automated test suite; it is verified by the build and
by exercising the hosted app (section 3).

## 3. Live smoke tests

### Health check

```bash
curl https://spotter-weather-truck-routing-api-0n1q.onrender.com/api/health/
```

Expected: `{"status": "ok"}` with HTTP 200.

### Route planning (Dallas, TX → Chicago, IL)

`departure` must be within the next 48 hours, so generate a fresh
timestamp instead of copying a fixed date:

```bash
DEPARTURE="$(date -u -d '+2 hours' '+%Y-%m-%dT%H:%M:%SZ')"   # Linux
# macOS: DEPARTURE="$(date -u -v+2H '+%Y-%m-%dT%H:%M:%SZ')"

curl -X POST https://spotter-weather-truck-routing-api-0n1q.onrender.com/api/routes/ \
  -H "Content-Type: application/json" \
  -d "{\"origin\": \"Dallas, TX\", \"destination\": \"Chicago, IL\",
       \"departure\": \"$DEPARTURE\", \"load_weight_lb\": 35000,
       \"sample_interval_miles\": 25}"
```

Expected: HTTP 200 with `recommended_route_id` and a `routes` array.
The routing provider returns up to three alternatives; on this
corridor it currently returns two. Each route carries
`distance_miles`, `duration_hours`, `eta`, `checkpoints` (weather and
risk sampled every 25 miles at the checkpoint ETA), and a `summary`
of low/moderate/high/severe/no-travel miles. Exact weather values
change with the forecast; distances are stable (~971 mi and ~922 mi).

A second pair worth trying: Houston, TX → Denver, CO with
`"load_weight_lb": 45000` and `"sample_interval_miles": 50`
(~1,034 mi recommended route, 22 checkpoints).

### Corridor heatmap

```bash
curl "https://spotter-weather-truck-routing-api-0n1q.onrender.com/api/heatmap/?origin=Dallas,%20TX&destination=Chicago,%20IL&hour_offset=24&load_weight_lb=35000"
```

Expected: HTTP 200 with `hour_offset`, `valid_time`, and `points`
(200 corridor points for this route at the default spacing).

### Error handling

Each of these returns HTTP 400 with the consistent shape
`{"error": "...", "code": "validation_error", "status": 400}` and a
message that says what to fix:

- Unknown city: `"origin": "Nowhereville, ZZ"`
- Missing field: send only `{"origin": "Dallas, TX"}`
- Overload: `"load_weight_lb": 90000` (allowed range is 0–80,000)

### Frontend

Open <https://spotter-weather-truck-routing-inky.vercel.app>, keep the
Dallas → Chicago preset (or enter any origin/destination, departure,
and load weight), and press **Find safest route**. Expected: route
alternatives drawn on the map coloured by risk, checkpoint markers
with weather/risk popups, a recommended route, summary cards, and a
heatmap toggle with a 0–48 hour slider.

## 4. Latest verification results

Verified against the live deployment on **2026-12-29** (times are
wall-clock for the full HTTP request from a remote machine; the
backend was already awake):

| Check | Result |
| --- | --- |
| Backend test suite | 29/29 pass (0.35 s), no network |
| Frontend production build | Pass, JS 314.6 kB / 96.8 kB gzip |
| `GET /api/health/` | 200 `{"status": "ok"}`, ~0.6 s |
| Dallas, TX → Chicago, IL (35,000 lb, 25 mi) | 200 in ~7.7 s; 2 routes; recommended 971.27 mi / 17.18 h / 40 checkpoints; alternative 922.29 mi / 17.23 h / 38 checkpoints; max risk low on both |
| Houston, TX → Denver, CO (45,000 lb, 50 mi) | 200; 2 routes; recommended 1,033.52 mi / 18.52 h / 22 checkpoints; alternative 1,118.80 mi / 19.39 h / 24 checkpoints; max risk low on both |
| Heatmap (Dallas → Chicago, +24 h) | 200 in ~1.6 s; 200 corridor points |
| Unknown city | 400, clear validation message |
| Missing field | 400, clear validation message |
| Overload (90,000 lb) | 400, clear validation message |
| Frontend page | 200, correct title, JS bundle loads |
| Frontend → backend wiring | Bundle points at the live API origin; CORS preflight from the frontend origin returns 204 with the matching `Access-Control-Allow-Origin` |

Notes: route/weather calls depend on the free OSRM and Open-Meteo
services, so first-call latency varies (one route call above took
~43 s end-to-end while upstream responses were slow; the same request
shape normally completes in a few seconds, and repeats are served
from cache). Weather and risk values reflect the live forecast at
test time and will differ on other days.

## 5. Secrets

This repository contains no credentials, passwords, tokens, or API
keys. Configuration is read from environment variables; only
`.env.example` placeholder files are committed, and `.env` is
git-ignored. The production `DJANGO_SECRET_KEY` is generated by the
hosting platform (`generateValue: true` in `render.yaml`) and never
stored in the repo. The app refuses to boot in production mode
without it.
