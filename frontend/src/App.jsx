import {
  useCallback, useEffect, useMemo, useRef, useState,
} from 'react';
import MapView from './components/MapView.jsx';
import RouteCard from './components/RouteCard.jsx';
import {
  AlertIcon, ClockIcon, LayersIcon, MoonIcon, PinIcon, RouteIcon,
  ScaleIcon, SunIcon, TruckIcon, WindIcon,
} from './components/icons.jsx';
import { fetchHeatmap, fetchRoutes } from './api.js';
import { formatDateTime } from './risk.js';

const PRESETS = [
  { label: 'Dallas, TX → Chicago, IL', origin: 'Dallas, TX', destination: 'Chicago, IL' },
  { label: 'Denver, CO → Kansas City, MO', origin: 'Denver, CO', destination: 'Kansas City, MO' },
];

function defaultDeparture() {
  const d = new Date(Date.now() + 60 * 60 * 1000);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function initialTheme() {
  try {
    const saved = localStorage.getItem('spotter-theme');
    if (saved === 'dark' || saved === 'light') return saved;
  } catch { /* storage unavailable */ }
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

export default function App() {
  const [theme, setTheme] = useState(initialTheme);
  const [origin, setOrigin] = useState('');
  const [destination, setDestination] = useState('');
  const [departure, setDeparture] = useState(defaultDeparture);
  const [loadWeight, setLoadWeight] = useState(35000);
  const [interval, setIntervalMiles] = useState(25);

  const [routes, setRoutes] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [assumptions, setAssumptions] = useState([]);
  const [hasSearched, setHasSearched] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [fieldErrors, setFieldErrors] = useState({});
  const [searchedLabels, setSearchedLabels] = useState({ origin: '', destination: '' });

  const [heatmapOn, setHeatmapOn] = useState(false);
  const [hourOffset, setHourOffset] = useState(0);
  const [heatmapPoints, setHeatmapPoints] = useState([]);
  const [heatmapValidTime, setHeatmapValidTime] = useState(null);
  const [heatmapLoading, setHeatmapLoading] = useState(false);
  const [heatmapError, setHeatmapError] = useState(null);

  const lastPayloadRef = useRef(null);
  const routeAbortRef = useRef(null);
  const heatAbortRef = useRef(null);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem('spotter-theme', theme); } catch { /* ignore */ }
  }, [theme]);

  const selectedRoute = useMemo(
    () => routes.find((r) => String(r.id) === String(selectedId)) || null,
    [routes, selectedId],
  );

  const validate = useCallback(() => {
    const errors = {};
    if (!origin.trim()) errors.origin = 'Enter an origin city.';
    if (!destination.trim()) errors.destination = 'Enter a destination city.';
    if (origin.trim() && destination.trim()
      && origin.trim().toLowerCase() === destination.trim().toLowerCase()) {
      errors.destination = 'Destination must differ from origin.';
    }
    if (!departure || Number.isNaN(new Date(departure).getTime())) {
      errors.departure = 'Choose a valid departure time.';
    }
    const weight = Number(loadWeight);
    if (!Number.isFinite(weight) || weight < 0 || weight > 80000) {
      errors.loadWeight = 'Load weight must be between 0 and 80,000 lb.';
    }
    setFieldErrors(errors);
    return Object.keys(errors).length === 0;
  }, [origin, destination, departure, loadWeight]);

  const runSearch = useCallback(async (payload) => {
    routeAbortRef.current?.abort();
    const controller = new AbortController();
    routeAbortRef.current = controller;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchRoutes(payload, controller.signal);
      const list = Array.isArray(data?.routes) ? data.routes : [];
      setRoutes(list);
      setAssumptions(Array.isArray(data?.assumptions) ? data.assumptions : []);
      setSearchedLabels({ origin: payload.origin, destination: payload.destination });
      const recommended = data?.recommended_route_id
        ?? list.find((r) => r.recommended)?.id
        ?? list[0]?.id
        ?? null;
      setSelectedId(recommended);
      setHasSearched(true);
      if (!list.length) {
        setError({ message: 'No routes were returned for this corridor. Try different cities or a later departure.' });
      }
    } catch (err) {
      if (err.name === 'AbortError') return;
      setError({ message: err.message || 'Something went wrong. Please retry.', code: err.code });
      setHasSearched(true);
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, []);

  const handleSubmit = (event) => {
    event.preventDefault();
    if (!validate()) return;
    const payload = {
      origin: origin.trim(),
      destination: destination.trim(),
      departure: new Date(departure).toISOString(),
      load_weight_lb: Number(loadWeight),
      sample_interval_miles: Number(interval),
    };
    lastPayloadRef.current = payload;
    runSearch(payload);
  };

  const applyPreset = (preset) => {
    setOrigin(preset.origin);
    setDestination(preset.destination);
    setFieldErrors((prev) => ({ ...prev, origin: undefined, destination: undefined }));
  };

  // Heatmap: debounced fetch whenever the toggle, slider or corridor changes.
  useEffect(() => {
    if (!heatmapOn) return undefined;
    const corridorOrigin = (searchedLabels.origin || origin).trim();
    const corridorDestination = (searchedLabels.destination || destination).trim();
    if (!corridorOrigin || !corridorDestination) {
      setHeatmapError('Enter an origin and destination first, then enable the heatmap.');
      return undefined;
    }
    const timer = setTimeout(async () => {
      heatAbortRef.current?.abort();
      const controller = new AbortController();
      heatAbortRef.current = controller;
      setHeatmapLoading(true);
      setHeatmapError(null);
      try {
        const data = await fetchHeatmap({
          origin: corridorOrigin,
          destination: corridorDestination,
          hourOffset,
          loadWeightLb: Number(loadWeight) || 0,
        }, controller.signal);
        setHeatmapPoints(Array.isArray(data?.points) ? data.points : []);
        setHeatmapValidTime(data?.valid_time || null);
      } catch (err) {
        if (err.name === 'AbortError') return;
        setHeatmapError(err.message || 'Heatmap could not be loaded.');
      } finally {
        if (!controller.signal.aborted) setHeatmapLoading(false);
      }
    }, 350);
    return () => clearTimeout(timer);
    // Before the first search the typed corridor is used; after a search the
    // searched corridor stays authoritative until the next submit.
  }, [heatmapOn, hourOffset, searchedLabels, loadWeight, origin, destination]);

  const heatmapTimeLabel = heatmapValidTime
    ? formatDateTime(heatmapValidTime)
    : `+${hourOffset} h from departure`;

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark"><TruckIcon width={22} height={22} /></span>
          <span>
            <strong>Spotter Labs</strong>
            <small>Weather-Aware Truck Routing</small>
          </span>
        </div>
        <div className="topbar-actions">
          <span className="topbar-note"><WindIcon width={15} height={15} /> Route risk by wind, rain &amp; snow</span>
          <button
            type="button"
            className="icon-button"
            onClick={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
            aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
            title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
          >
            {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
          </button>
        </div>
      </header>

      <main className="layout">
        <aside className="panel">
          <section className="card form-card" aria-labelledby="plan-heading">
            <h1 id="plan-heading">Plan a route</h1>
            <p className="lede">
              Compare corridors by forecast weather at checkpoints along the way,
              weighted for your load.
            </p>

            <div className="presets" aria-label="Demo corridors">
              {PRESETS.map((preset) => (
                <button key={preset.label} type="button" className="chip" onClick={() => applyPreset(preset)}>
                  {preset.label}
                </button>
              ))}
            </div>

            <form onSubmit={handleSubmit} noValidate>
              <label className="field">
                <span><PinIcon width={14} height={14} /> Origin</span>
                <input
                  type="text" value={origin} autoComplete="off"
                  placeholder="e.g. Dallas, TX"
                  onChange={(e) => setOrigin(e.target.value)}
                  aria-invalid={Boolean(fieldErrors.origin)}
                />
                {fieldErrors.origin && <small className="field-error">{fieldErrors.origin}</small>}
              </label>

              <label className="field">
                <span><PinIcon width={14} height={14} /> Destination</span>
                <input
                  type="text" value={destination} autoComplete="off"
                  placeholder="e.g. Chicago, IL"
                  onChange={(e) => setDestination(e.target.value)}
                  aria-invalid={Boolean(fieldErrors.destination)}
                />
                {fieldErrors.destination && <small className="field-error">{fieldErrors.destination}</small>}
              </label>

              <label className="field">
                <span><ClockIcon width={14} height={14} /> Departure</span>
                <input
                  type="datetime-local" value={departure}
                  onChange={(e) => setDeparture(e.target.value)}
                  aria-invalid={Boolean(fieldErrors.departure)}
                />
                {fieldErrors.departure && <small className="field-error">{fieldErrors.departure}</small>}
              </label>

              <div className="field">
                <span className="field-label" id="load-label">
                  <ScaleIcon width={14} height={14} /> Load weight
                </span>
                <div className="load-row">
                  <input
                    type="range" min="0" max="80000" step="1000"
                    value={Math.min(80000, Math.max(0, Number(loadWeight) || 0))}
                    onChange={(e) => setLoadWeight(Number(e.target.value))}
                    aria-labelledby="load-label"
                  />
                  <span className="load-number">
                    <input
                      type="number" min="0" max="80000" step="500" value={loadWeight}
                      onChange={(e) => setLoadWeight(e.target.value)}
                      aria-label="Load weight in pounds"
                      aria-invalid={Boolean(fieldErrors.loadWeight)}
                    />
                    <small>lb</small>
                  </span>
                </div>
                {fieldErrors.loadWeight && <small className="field-error">{fieldErrors.loadWeight}</small>}
              </div>

              <label className="field">
                <span><RouteIcon width={14} height={14} /> Weather sample interval</span>
                <select value={interval} onChange={(e) => setIntervalMiles(Number(e.target.value))}>
                  <option value={10}>Every 10 miles</option>
                  <option value={25}>Every 25 miles</option>
                  <option value={50}>Every 50 miles</option>
                </select>
              </label>

              <button type="submit" className="primary-button" disabled={loading}>
                {loading ? <span className="spinner" aria-hidden="true" /> : <RouteIcon width={17} height={17} />}
                {loading ? 'Checking routes…' : 'Find safest route'}
              </button>
            </form>
          </section>

          {error && (
            <div className="error-banner" role="alert">
              <AlertIcon />
              <span>{error.message}</span>
              {lastPayloadRef.current && (
                <button type="button" onClick={() => runSearch(lastPayloadRef.current)} disabled={loading}>
                  Retry
                </button>
              )}
            </div>
          )}

          <section className="card heatmap-card" aria-labelledby="heatmap-heading">
            <div className="heatmap-head">
              <h2 id="heatmap-heading"><LayersIcon width={16} height={16} /> Corridor heatmap</h2>
              <button
                type="button"
                className={`switch${heatmapOn ? ' on' : ''}`}
                role="switch" aria-checked={heatmapOn}
                aria-label="Toggle corridor heatmap"
                onClick={() => setHeatmapOn((v) => !v)}
              >
                <span />
              </button>
            </div>
            <p className="muted">
              Forecast risk across the corridor over the next 48 hours.
            </p>
            <label className="field">
              <span>Forecast hour: <strong>+{hourOffset} h</strong></span>
              <input
                type="range" min="0" max="48" step="1" value={hourOffset}
                disabled={!heatmapOn}
                onChange={(e) => setHourOffset(Number(e.target.value))}
                aria-label="Heatmap hour offset, 0 to 48 hours"
              />
            </label>
            <div className="heatmap-meta">
              <span>{heatmapOn ? `Valid: ${heatmapTimeLabel}` : 'Heatmap is off'}</span>
              {heatmapOn && heatmapLoading && <span className="inline-loading"><span className="spinner small" /> Updating…</span>}
              {heatmapOn && !heatmapLoading && !heatmapError && (
                <span>{heatmapPoints.length} corridor points</span>
              )}
            </div>
            {heatmapError && <p className="field-error" role="alert">{heatmapError}</p>}
          </section>

          {routes.length > 0 && (
            <section aria-labelledby="routes-heading" className="routes-section">
              <h2 id="routes-heading" className="section-title">
                {routes.length} route{routes.length === 1 ? '' : 's'} compared
              </h2>
              <div className="route-list">
                {routes.map((route, i) => (
                  <RouteCard
                    key={route.id ?? i}
                    route={route}
                    index={i}
                    selected={String(route.id) === String(selectedId)}
                    onSelect={setSelectedId}
                  />
                ))}
              </div>
              {selectedRoute && (
                <p className="muted checkpoint-note">
                  Showing {(selectedRoute.checkpoints || []).length} weather checkpoints
                  for the selected route. Select a checkpoint on the map for wind, rain and snow detail.
                </p>
              )}
            </section>
          )}

          {!hasSearched && !loading && (
            <section className="card empty-card">
              <h2>How it works</h2>
              <ol>
                <li>Enter a corridor, departure time and load weight.</li>
                <li>Weather is sampled at checkpoints along each route.</li>
                <li>Routes are ranked by risk miles — the safest is recommended.</li>
                <li>Use the heatmap slider to see risk shift over 48 hours.</li>
              </ol>
            </section>
          )}
        </aside>

        <section className="map-column" aria-label="Map">
          <MapView
            routes={routes}
            selectedId={selectedId}
            onSelect={setSelectedId}
            heatmapOn={heatmapOn}
            heatmapPoints={heatmapPoints}
            loading={loading}
            hasSearched={hasSearched}
            originLabel={searchedLabels.origin}
            destinationLabel={searchedLabels.destination}
          />
        </section>
      </main>

      <footer className="footer">
        {assumptions.length > 0 ? (
          <>
            <strong>Assumptions</strong>
            <ul>
              {assumptions.map((item, i) => <li key={i}>{item}</li>)}
            </ul>
          </>
        ) : (
          <span>
            Forecasts are estimates sampled along each corridor. Always confirm
            conditions and restrictions before dispatch.
          </span>
        )}
      </footer>
    </div>
  );
}
