const BASE = "/api";

async function request(path, options) {
  let res;
  try {
    res = await fetch(`${BASE}${path}`, options);
  } catch {
    throw new Error("Could not reach the local service. Make sure the backend is running.");
  }
  if (!res.ok) {
    let detail;
    try { detail = (await res.json()).detail; } catch { /* non-JSON error */ }
    throw new Error(typeof detail === "string" ? detail : `Service error (${res.status}).`);
  }
  if (res.status === 204) return null;
  return res.json();
}

export const fetchObservations = (limit = 20, offset = 0) => request(`/observations?limit=${limit}&offset=${offset}`);
export const searchObservations = (query, limit = 50, offset = 0) => request(`/observations/search?q=${encodeURIComponent(query)}&limit=${limit}&offset=${offset}`);
export const fetchObservation = (id) => request(`/observations/${id}`);
export const fetchStats = () => request("/stats");
export const fetchSettings = () => request("/settings");
export const fetchRecognitionCapabilities = () => request("/recognition/capabilities");
export const recognizeSnapshot = (id, capability) => request(`/observations/${id}/recognition/${capability}`, { method: "POST" });
export const deleteObservation = (id) => request(`/observations/${id}`, { method: "DELETE" });
export const createObservation = (data) => request("/observations", {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
});
export const updateObservation = (id, data) => request(`/observations/${id}`, {
  method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
});
export const uploadSnapshot = (id, file) => request(`/observations/${id}/snapshot`, {
  method: "PUT", headers: { "Content-Type": file.type }, body: file,
});
export const removeSnapshot = (id) => request(`/observations/${id}/snapshot`, { method: "DELETE" });
export const updateSettings = (data) => request("/settings", {
  method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
});
