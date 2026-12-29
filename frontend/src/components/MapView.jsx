import { memo, useEffect, useRef } from 'react';
import L from 'leaflet';
import { RISK_ORDER, capList, formatDateTime, formatNumber, riskMeta } from '../risk.js';

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;').replaceAll("'", '&#39;');
}

function pinIcon(letter, className) {
  return L.divIcon({
    className: 'pin-wrap',
    html: `<span class="pin ${className}"><span>${letter}</span></span>`,
    iconSize: [30, 38],
    iconAnchor: [15, 36],
    popupAnchor: [0, -34],
  });
}

function checkpointPopup(cp) {
  const meta = riskMeta(cp.risk);
  return `
    <div class="cp-popup">
      <div class="cp-popup-head">
        <strong>Mile ${escapeHtml(formatNumber(cp.mile))}</strong>
        <span class="risk-badge" style="background:${meta.soft};color:${meta.color};border-color:${meta.color}">${escapeHtml(meta.label)}</span>
      </div>
      <dl>
        <div><dt>ETA</dt><dd>${escapeHtml(formatDateTime(cp.eta))}</dd></div>
        <div><dt>Wind</dt><dd>${escapeHtml(formatNumber(cp.wind_mph, 1))} mph</dd></div>
        <div><dt>Rain</dt><dd>${escapeHtml(formatNumber(cp.rain_in_hr, 2))} in/hr</dd></div>
        <div><dt>Snow</dt><dd>${escapeHtml(formatNumber(cp.snow_in_hr, 2))} in/hr</dd></div>
        ${cp.risk_score != null ? `<div><dt>Risk score</dt><dd>${escapeHtml(formatNumber(cp.risk_score, 2))}</dd></div>` : ''}
      </dl>
    </div>`;
}

function MapView({ routes, selectedId, onSelect, heatmapOn, heatmapPoints, loading, hasSearched, originLabel, destinationLabel }) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const layersRef = useRef(null);
  const fitKeyRef = useRef('');
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  // Initialise the map once.
  useEffect(() => {
    if (mapRef.current || !containerRef.current) return undefined;
    const map = L.map(containerRef.current, { scrollWheelZoom: true, zoomControl: true })
      .setView([39.5, -98.35], 4);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 18,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors',
    }).addTo(map);
    layersRef.current = {
      heat: L.layerGroup().addTo(map),
      routes: L.layerGroup().addTo(map),
      checkpoints: L.layerGroup().addTo(map),
      pins: L.layerGroup().addTo(map),
    };
    mapRef.current = map;
    const onResize = () => map.invalidateSize();
    window.addEventListener('resize', onResize);
    const t = setTimeout(onResize, 150);
    return () => {
      clearTimeout(t);
      window.removeEventListener('resize', onResize);
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Route polylines + origin/destination pins.
  useEffect(() => {
    const map = mapRef.current;
    const layers = layersRef.current;
    if (!map || !layers) return;
    layers.routes.clearLayers();
    layers.pins.clearLayers();
    if (!routes.length) return;

    const ordered = [...routes].sort((a, b) => {
      if (String(a.id) === String(selectedId)) return 1;
      if (String(b.id) === String(selectedId)) return -1;
      return 0;
    });

    const allLatLngs = [];
    ordered.forEach((route) => {
      const latLngs = (route.geometry || [])
        .filter((p) => Array.isArray(p) && p.length >= 2)
        .map(([lng, lat]) => [lat, lng]);
      if (latLngs.length < 2) return;
      allLatLngs.push(...latLngs);
      const isSelected = String(route.id) === String(selectedId);
      const color = riskMeta(route.summary?.max_risk || route.summary?.average_risk).color;
      // Soft casing under the selected / recommended route for emphasis.
      if (isSelected) {
        L.polyline(latLngs, { color: '#ffffff', weight: 11, opacity: 0.85, lineJoin: 'round' })
          .addTo(layers.routes);
      }
      const line = L.polyline(latLngs, {
        color,
        weight: isSelected ? 7 : 4,
        opacity: isSelected ? 1 : 0.45,
        dashArray: isSelected ? null : '2 6',
        lineCap: 'round',
        lineJoin: 'round',
      }).addTo(layers.routes);
      line.on('click', () => onSelectRef.current(route.id));
      line.bindTooltip(
        `${route.recommended ? 'Recommended route' : 'Alternative route'} — max risk ${riskMeta(route.summary?.max_risk).label}`,
        { sticky: true },
      );
    });

    const selected = routes.find((r) => String(r.id) === String(selectedId)) || routes[0];
    const geom = (selected?.geometry || []).filter((p) => Array.isArray(p) && p.length >= 2);
    if (geom.length >= 2) {
      const [oLng, oLat] = geom[0];
      const [dLng, dLat] = geom[geom.length - 1];
      L.marker([oLat, oLng], { icon: pinIcon('A', 'pin-origin'), title: originLabel || 'Origin' })
        .bindPopup(`<strong>Origin</strong><br>${escapeHtml(originLabel || '')}`)
        .addTo(layers.pins);
      L.marker([dLat, dLng], { icon: pinIcon('B', 'pin-destination'), title: destinationLabel || 'Destination' })
        .bindPopup(`<strong>Destination</strong><br>${escapeHtml(destinationLabel || '')}`)
        .addTo(layers.pins);
    }

    const fitKey = routes.map((r) => `${r.id}:${(r.geometry || []).length}`).join('|');
    if (allLatLngs.length && fitKey !== fitKeyRef.current) {
      fitKeyRef.current = fitKey;
      map.fitBounds(L.latLngBounds(allLatLngs), { padding: [36, 36] });
    }
  }, [routes, selectedId, originLabel, destinationLabel]);

  // Checkpoint markers for the selected route only (capped for performance).
  useEffect(() => {
    const layers = layersRef.current;
    if (!layers) return;
    layers.checkpoints.clearLayers();
    const selected = routes.find((r) => String(r.id) === String(selectedId));
    if (!selected) return;
    capList(selected.checkpoints || [], 160).forEach((cp) => {
      if (!Number.isFinite(Number(cp.lat)) || !Number.isFinite(Number(cp.lng))) return;
      const meta = riskMeta(cp.risk);
      L.circleMarker([cp.lat, cp.lng], {
        radius: cp.risk === 'severe' || cp.risk === 'no_travel' ? 8 : 6,
        color: '#ffffff', weight: 2, fillColor: meta.color, fillOpacity: 0.95,
      })
        .bindPopup(checkpointPopup(cp), { maxWidth: 280 })
        .addTo(layers.checkpoints);
    });
  }, [routes, selectedId]);

  // Heatmap corridor circles.
  useEffect(() => {
    const layers = layersRef.current;
    if (!layers) return;
    layers.heat.clearLayers();
    if (!heatmapOn) return;
    capList(heatmapPoints || [], 900).forEach((pt) => {
      if (!Number.isFinite(Number(pt.lat)) || !Number.isFinite(Number(pt.lng))) return;
      const meta = riskMeta(pt.risk);
      const score = Number.isFinite(Number(pt.risk_score)) ? Math.min(1, Math.max(0, Number(pt.risk_score))) : 0.4;
      L.circleMarker([pt.lat, pt.lng], {
        radius: 7 + score * 13,
        stroke: false,
        fillColor: meta.color,
        fillOpacity: 0.28 + score * 0.4,
        interactive: false,
      }).addTo(layers.heat);
    });
  }, [heatmapOn, heatmapPoints]);

  return (
    <div className="map-shell">
      <div ref={containerRef} className="map" role="application" aria-label="Route map" />

      <div className="map-legend" aria-label="Risk legend">
        <span className="map-legend-title">Risk</span>
        {RISK_ORDER.map((risk) => (
          <span key={risk} className="legend-item">
            <span className="legend-dot" style={{ background: riskMeta(risk).color }} />
            {riskMeta(risk).label}
          </span>
        ))}
      </div>

      {!hasSearched && !loading && (
        <div className="map-empty">
          <strong>Plan a weather-aware route</strong>
          <span>Enter an origin and destination, or pick a demo corridor, to compare route risk on the map.</span>
        </div>
      )}

      {loading && (
        <div className="map-loading" role="status" aria-live="polite">
          <div className="skeleton-line wide" />
          <div className="skeleton-line" />
          <div className="skeleton-line short" />
          <span>Checking weather along every corridor…</span>
        </div>
      )}
    </div>
  );
}

export default memo(MapView);
