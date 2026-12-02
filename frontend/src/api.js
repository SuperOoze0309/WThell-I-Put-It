const BASE = "/api";
const REQUEST_TIMEOUT_MS = 10000;
const RECOGNITION_TIMEOUT_MS = 40000;
const SNAPSHOT_TIMEOUT_MS = 45000;

async function request(path, options = {}, {
  timeoutMs = REQUEST_TIMEOUT_MS,
  changesData = Boolean(options.method && options.method !== "GET"),
} = {}) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  let writeHint = "";
  if (changesData) {
    writeHint = options.headers?.["Idempotency-Key"]
      ? " Try saving this form again as it is. Check your records first if you edit a field or select the photo again."
      : " Check the record before trying again. Your change may already have been saved.";
  }
  try {
    const response = await fetch(`${BASE}${path}`, { ...options, signal: controller.signal })
      .catch(() => {
        throw new Error("Could not reach the local service. Make sure the backend is running." + writeHint);
      });
    if (response.status === 204) return null;
    const isJson = response.headers.get("content-type")?.includes("application/json");
    if (!response.ok) {
      const detail = isJson ? (await response.json().catch(() => null))?.detail : null;
      if (typeof detail === "string") throw new Error(detail);
      if (response.status >= 500) {
        throw new Error(`The local service returned an error (${response.status}). Check that the backend is running.` + writeHint);
      }
      throw new Error(`Service error (${response.status}).`);
    }
    if (!isJson) throw new Error("This page is not connected to the Where backend. Open the app from its local server." + writeHint);
    return await response.json().catch(() => {
      throw new Error("The local service sent an unreadable response." + writeHint);
    });
  } catch (error) {
    if (controller.signal.aborted) {
      throw new Error("The local service took too long to respond." + (writeHint || " Try again once the service is available."));
    }
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}

export const fetchObservations = (limit = 20, offset = 0) => request(`/observations?limit=${limit}&offset=${offset}`);
export const searchObservations = (query, limit = 50, offset = 0) => request(`/observations/search?q=${encodeURIComponent(query)}&limit=${limit}&offset=${offset}`);
export const fetchObservation = (id) => request(`/observations/${id}`);
export const fetchStats = () => request("/stats");
export const snapshotUrl = (filename, preview = false) => `${BASE}/snapshots/${encodeURIComponent(filename)}${preview ? "?preview=true" : ""}`;
export const fetchSettings = () => request("/settings");
export const fetchRecognitionCapabilities = () => request("/recognition/capabilities");
export const recognizeSnapshot = (id, capability) => request(`/observations/${id}/recognition/${capability}`, {
  method: "POST",
}, { timeoutMs: RECOGNITION_TIMEOUT_MS, changesData: false });
export const deleteObservation = (id) => request(`/observations/${id}`, { method: "DELETE" });
export const createObservation = (data, idempotencyKey) => request("/observations", {
  method: "POST", headers: { "Content-Type": "application/json", ...(idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {}) }, body: JSON.stringify(data),
});
export const createObservationWithSnapshot = (data, file, idempotencyKey) => {
  const body = new FormData();
  body.append("observation", JSON.stringify(data));
  body.append("snapshot", file, file.name);
  return request("/observations/with-snapshot", { method: "POST", body, ...(idempotencyKey ? { headers: { "Idempotency-Key": idempotencyKey } } : {}) }, { timeoutMs: SNAPSHOT_TIMEOUT_MS });
};
export const updateObservation = (id, data) => request(`/observations/${id}`, {
  method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
});
export const uploadSnapshot = (id, file) => request(`/observations/${id}/snapshot`, {
  method: "PUT", headers: { "Content-Type": file.type }, body: file,
}, { timeoutMs: SNAPSHOT_TIMEOUT_MS });
export const removeSnapshot = (id) => request(`/observations/${id}/snapshot`, { method: "DELETE" });
export const updateSettings = (data) => request("/settings", {
  method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
});
