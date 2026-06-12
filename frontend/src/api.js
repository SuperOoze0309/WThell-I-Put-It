const BASE = "/api";

async function request(path) {
  const res = await fetch(`${BASE}${path}`);
  if (!res.ok) throw new Error(`API error: ${res.status}`);
  return res.json();
}

export function fetchObservations(limit = 20, offset = 0) {
  return request(`/observations?limit=${limit}&offset=${offset}`);
}

export function searchObservations(query) {
  return request(`/observations/search?q=${encodeURIComponent(query)}`);
}

export function fetchObservation(id) {
  return request(`/observations/${id}`);
}

export function fetchStats() {
  return request("/stats");
}

export function fetchSettings() {
  return request("/settings");
}

export async function updateSettings(data) {
  const res = await fetch(`${BASE}/settings`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!res.ok) throw new Error(`API error: ${res.status}`);
  return res.json();
}
