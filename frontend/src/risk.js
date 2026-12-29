export const RISK_ORDER = ['low', 'moderate', 'high', 'severe', 'no_travel'];

export const RISK_META = {
  low: { label: 'Low', color: '#16a34a', soft: '#dcfce7' },
  moderate: { label: 'Moderate', color: '#ca8a04', soft: '#fef9c3' },
  high: { label: 'High', color: '#ea580c', soft: '#ffedd5' },
  severe: { label: 'Severe', color: '#dc2626', soft: '#fee2e2' },
  no_travel: { label: 'No Travel', color: '#7e22ce', soft: '#f3e8ff' },
};

export function riskMeta(risk) {
  if (typeof risk === 'number' && Number.isFinite(risk)) {
    // Tolerate a numeric average-risk score (0–1, or 0–100) from the API.
    const score = risk > 1 ? risk / 100 : risk;
    if (score < 0.25) return RISK_META.low;
    if (score < 0.5) return RISK_META.moderate;
    if (score < 0.7) return RISK_META.high;
    if (score < 0.9) return RISK_META.severe;
    return RISK_META.no_travel;
  }
  return RISK_META[risk] || RISK_META.moderate;
}

export function riskLabel(risk) {
  return riskMeta(risk).label;
}

/** Evenly cap a list so the map stays responsive on long corridors. */
export function capList(list, max) {
  if (!Array.isArray(list) || list.length <= max) return list || [];
  const step = list.length / max;
  const out = [];
  for (let i = 0; i < max; i += 1) out.push(list[Math.floor(i * step)]);
  return out;
}

export function formatDateTime(value) {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleString(undefined, {
    weekday: 'short', month: 'short', day: 'numeric',
    hour: 'numeric', minute: '2-digit',
  });
}

export function formatNumber(value, digits = 0) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  return n.toLocaleString(undefined, {
    minimumFractionDigits: digits, maximumFractionDigits: digits,
  });
}

export function formatDuration(hours) {
  const h = Number(hours);
  if (!Number.isFinite(h)) return '—';
  const totalMinutes = Math.round(h * 60);
  const hh = Math.floor(totalMinutes / 60);
  const mm = totalMinutes % 60;
  if (hh === 0) return `${mm} min`;
  return mm ? `${hh} h ${mm} min` : `${hh} h`;
}
