// Sample API response for local component sanity checks only.
// It is intentionally NOT imported by the production UI path.
export const sampleRoutesResponse = {
  recommended_route_id: 'route-1',
  assumptions: ['Weather sampled at checkpoints along each corridor.'],
  routes: [
    {
      id: 'route-1',
      distance_miles: 925,
      duration_hours: 14.2,
      eta: '2026-01-01T20:12:00Z',
      recommended: true,
      geometry: [[-96.8, 32.78], [-94.5, 35.4], [-90.05, 35.15], [-87.63, 41.88]],
      checkpoints: [
        { mile: 0, lat: 32.78, lng: -96.8, eta: '2026-01-01T06:00:00Z', wind_mph: 8, rain_in_hr: 0, snow_in_hr: 0, risk: 'low', risk_score: 0.1 },
        { mile: 500, lat: 35.15, lng: -90.05, eta: '2026-01-01T13:40:00Z', wind_mph: 22, rain_in_hr: 0.12, snow_in_hr: 0, risk: 'moderate', risk_score: 0.45 },
      ],
      summary: {
        low_miles: 700, moderate_miles: 180, high_miles: 45,
        severe_miles: 0, no_travel_miles: 0, average_risk: 'low', max_risk: 'high',
      },
    },
  ],
};
