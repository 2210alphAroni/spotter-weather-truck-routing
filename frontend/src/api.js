const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '');

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
      ...options,
    });
  } catch {
    const err = new Error('Could not reach the routing service. Check that the backend is running, then retry.');
    err.code = 'network_error';
    throw err;
  }

  let data = null;
  try { data = await response.json(); } catch { /* non-JSON body */ }

  if (!response.ok) {
    const err = new Error(
      (data && (data.error || data.detail || data.message))
      || `Request failed (${response.status}). Please retry.`,
    );
    err.code = (data && data.code) || `http_${response.status}`;
    err.status = (data && data.status) || response.status;
    throw err;
  }
  return data;
}

export function fetchRoutes(payload, signal) {
  return request('/api/routes/', {
    method: 'POST',
    body: JSON.stringify(payload),
    signal,
  });
}

export function fetchHeatmap({ origin, destination, hourOffset, loadWeightLb }, signal) {
  const params = new URLSearchParams({
    origin,
    destination,
    hour_offset: String(hourOffset),
    load_weight_lb: String(loadWeightLb),
  });
  return request(`/api/heatmap/?${params.toString()}`, { signal });
}
