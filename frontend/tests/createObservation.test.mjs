import test from "node:test";
import assert from "node:assert/strict";
import { createObservation, createObservationWithSnapshot } from "../src/api.js";

test("a record with a photo is sent in one multipart request", async (t) => {
  const originalFetch = globalThis.fetch;
  t.after(() => { globalThis.fetch = originalFetch; });
  const requests = [];
  globalThis.fetch = async (path, options) => {
    requests.push({ path, options });
    return new Response(JSON.stringify({ id: 42, object_name: "keys" }), { headers: { "Content-Type": "application/json" } });
  };
  const data = { object_name: "keys", location_hint: "desk", observed_at: null };
  const image = new File([new Uint8Array([1, 2, 3])], "snapshot.jpg", { type: "image/jpeg" });
  const result = await createObservationWithSnapshot(data, image, "test-request-id");
  assert.equal(result.id, 42);
  assert.equal(requests.length, 1);
  assert.equal(requests[0].path, "/api/observations/with-snapshot");
  assert.equal(requests[0].options.method, "POST");
  assert.ok(requests[0].options.body instanceof FormData);
  assert.deepEqual(JSON.parse(requests[0].options.body.get("observation")), data);
  const sent = requests[0].options.body.get("snapshot");
  assert.equal(sent.name, image.name);
  assert.equal(sent.type, image.type);
  assert.deepEqual([...new Uint8Array(await sent.arrayBuffer())], [1, 2, 3]);
  assert.equal(requests[0].options.headers["Idempotency-Key"], "test-request-id");
  assert.equal(requests[0].options.headers["Content-Type"], undefined, "browser supplies multipart boundary");
});

test("a record without a photo still uses the JSON endpoint", async (t) => {
  const originalFetch = globalThis.fetch;
  t.after(() => { globalThis.fetch = originalFetch; });
  let captured;
  globalThis.fetch = async (path, options) => {
    captured = { path, options };
    return new Response(JSON.stringify({ id: 1 }), { headers: { "Content-Type": "application/json" } });
  };
  await createObservation({ object_name: "phone" }, "test-text-id");
  assert.equal(captured.path, "/api/observations");
  assert.equal(captured.options.headers["Content-Type"], "application/json");
  assert.equal(captured.options.headers["Idempotency-Key"], "test-text-id");
  assert.deepEqual(JSON.parse(captured.options.body), { object_name: "phone" });
});
