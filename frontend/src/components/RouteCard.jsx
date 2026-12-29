import { memo } from 'react';
import {
  RISK_ORDER, formatDateTime, formatDuration, formatNumber, riskMeta,
} from '../risk.js';
import { CheckIcon, ClockIcon, RouteIcon } from './icons.jsx';

export function RiskBadge({ risk }) {
  const meta = riskMeta(risk);
  return (
    <span
      className="risk-badge"
      style={{ background: meta.soft, color: meta.color, borderColor: meta.color }}
    >
      <span className="legend-dot" style={{ background: meta.color }} />
      {meta.label}
    </span>
  );
}

function RouteCard({ route, index, selected, onSelect }) {
  const summary = route.summary || {};
  const segments = RISK_ORDER.map((risk) => ({
    risk,
    miles: Number(summary[`${risk}_miles`]) || 0,
  }));
  const total = segments.reduce((sum, s) => sum + s.miles, 0)
    || Number(route.distance_miles) || 1;
  const routeColor = riskMeta(summary.max_risk || summary.average_risk).color;

  return (
    <button
      type="button"
      className={`route-card${selected ? ' selected' : ''}`}
      style={{ '--route-color': routeColor }}
      onClick={() => onSelect(route.id)}
      aria-pressed={selected}
    >
      <span className="route-card-head">
        <span className="route-name">
          <RouteIcon width={16} height={16} />
          Route {index + 1}
        </span>
        {route.recommended && (
          <span className="recommended-badge"><CheckIcon width={13} height={13} /> Recommended</span>
        )}
      </span>

      <span className="route-stats">
        <span><strong>{formatNumber(route.distance_miles)}</strong><small>miles</small></span>
        <span><strong>{formatDuration(route.duration_hours)}</strong><small>drive time</small></span>
        <span className="route-eta">
          <strong><ClockIcon width={14} height={14} /> {formatDateTime(route.eta)}</strong>
          <small>ETA (local)</small>
        </span>
      </span>

      <span
        className="risk-bar"
        role="img"
        aria-label={segments.map((s) => `${riskMeta(s.risk).label} ${formatNumber(s.miles)} miles`).join(', ')}
      >
        {segments.filter((s) => s.miles > 0).map((s) => (
          <span
            key={s.risk}
            style={{ width: `${Math.max(1.5, (s.miles / total) * 100)}%`, background: riskMeta(s.risk).color }}
            title={`${riskMeta(s.risk).label}: ${formatNumber(s.miles)} mi`}
          />
        ))}
      </span>
      <span className="risk-bar-labels">
        {segments.filter((s) => s.miles > 0).map((s) => (
          <span key={s.risk}>
            <span className="legend-dot" style={{ background: riskMeta(s.risk).color }} />
            {riskMeta(s.risk).label} {formatNumber(s.miles)} mi
          </span>
        ))}
      </span>

      <span className="route-risk-row">
        <span>Average <RiskBadge risk={summary.average_risk} /></span>
        <span>Max <RiskBadge risk={summary.max_risk} /></span>
      </span>
    </button>
  );
}

export default memo(RouteCard);
