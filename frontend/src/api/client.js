const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
export const WS_BASE = import.meta.env.VITE_WS_BASE_URL || "ws://localhost:8000";

export async function apiRequest(path, options = {}) {
  const token = localStorage.getItem("pravaah_token");
  const headers = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.headers || {}),
  };

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

export const api = {
  health: () => apiRequest("/health"),
  login: (employee_code, password) =>
    apiRequest("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ employee_code, password }),
    }),
  locations: () => apiRequest("/api/v1/locations"),
  routes: () => apiRequest("/api/v1/routes"),
  buses: (params = {}) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== "" && v !== null && v !== undefined)
    ).toString();
    return apiRequest(`/api/v1/fleet/buses${qs ? `?${qs}` : ""}`);
  },
  demandAnalytics: () => apiRequest("/api/v1/analytics/demand"),
  latestForecasts: () => apiRequest("/api/v1/forecasts/latest"),
  runForecasts: (body) =>
    apiRequest("/api/v1/forecasts/run", { method: "POST", body: JSON.stringify(body) }),
  latestAllocation: () => apiRequest("/api/v1/allocations/latest"),
  generateAllocation: (body) =>
    apiRequest("/api/v1/allocations/generate", { method: "POST", body: JSON.stringify(body) }),
  runSweep: () => apiRequest("/api/v1/reallocations/sweep", { method: "POST" }),
  kpis: () => apiRequest("/api/v1/kpis"),
  shortageAlerts: () => apiRequest("/api/v1/reallocations/alerts"),
  decideReallocation: (alertId, body) =>
    apiRequest(`/api/v1/reallocations/${alertId}/decision`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  incidents: () => apiRequest("/api/v1/incidents"),
  createIncident: (body) =>
    apiRequest("/api/v1/incidents", { method: "POST", body: JSON.stringify(body) }),
  resolveIncident: (id) =>
    apiRequest(`/api/v1/incidents/${id}/resolve`, { method: "POST" }),
  conductorTrip: () => apiRequest("/api/v1/conductor/trip/current"),
  conductorOccupancy: (body) =>
    apiRequest("/api/v1/conductor/occupancy", { method: "POST", body: JSON.stringify(body) }),
  acknowledgeNotification: (id) =>
    apiRequest(`/api/v1/conductor/notifications/${id}/acknowledge`, { method: "POST" }),
  arriveNotification: (id) =>
    apiRequest(`/api/v1/conductor/notifications/${id}/arrive`, { method: "POST" }),
  submitShortageAlert: (body) =>
    apiRequest("/api/v1/alerts/shortage", { method: "POST", body: JSON.stringify(body) }),
  pilgrimSummary: (lang = "en", lat = 17.0005, lng = 81.7725) =>
    apiRequest(`/api/v1/pilgrim/summary?lang=${lang}&lat=${lat}&lng=${lng}`),
  pilgrimDiscover: ({ origin_id, dest_id, lat = 17.0005, lng = 81.7725, lang = "en" }) => {
    const qs = new URLSearchParams({
      dest_id: String(dest_id),
      lat: String(lat),
      lng: String(lng),
      lang,
      ...(origin_id ? { origin_id: String(origin_id) } : {}),
    }).toString();
    return apiRequest(`/api/v1/pilgrim/discover?${qs}`);
  },
  pilgrimVoiceSearch: (body) =>
    apiRequest("/api/v1/pilgrim/voice-search", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  pilgrimVoiceTranscribe: async (wavBlob, lang = "en") => {
    const form = new FormData();
    form.append("audio", wavBlob, "voice.wav");
    form.append("lang", lang);
    const res = await fetch(`${API_BASE}/api/v1/pilgrim/voice-transcribe`, {
      method: "POST",
      body: form,
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(body.detail || `HTTP ${res.status}`);
    }
    return res.json();
  },
  postBathRequest: (body) =>
    apiRequest("/api/v1/pilgrim/post-bath/requests", { method: "POST", body: JSON.stringify(body) }),
  pilgrimPostBathShuttles: (lang = "en") =>
    apiRequest(`/api/v1/pilgrim/post-bath/shuttles?lang=${lang}`),
  pilgrimNearbyPlaces: ({ origin_id, lat = 17.0005, lng = 81.7725, lang = "en" }) => {
    const qs = new URLSearchParams({
      lat: String(lat),
      lng: String(lng),
      lang,
      ...(origin_id ? { origin_id: String(origin_id) } : {}),
    }).toString();
    return apiRequest(`/api/v1/pilgrim/nearby-places?${qs}`);
  },
  adminPostBathClusters: () => apiRequest("/api/v1/post-bath/clusters"),
  dispatchPostBathShuttle: (shuttle_id, bus_id = null) =>
    apiRequest("/api/v1/post-bath/shuttles/dispatch", {
      method: "POST",
      body: JSON.stringify({ shuttle_id, bus_id }),
    }),
};
