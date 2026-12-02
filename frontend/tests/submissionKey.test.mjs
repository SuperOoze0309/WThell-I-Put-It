import test from "node:test";
import assert from "node:assert/strict";
import { createSubmissionKeyCache, secureSubmissionKey } from "../src/submissionKey.js";

test("unchanged payload and photo reuse a key, while submitted changes get a new key", () => {
  let count = 0;
  const getKey = createSubmissionKeyCache(() => `key-${++count}`);
  const data = { object_name: "keys", observed_at: null };
  const photo = new File(["abc"], "same.jpg", { type: "image/jpeg" });
  assert.equal(getKey(data, photo), "key-1");
  assert.equal(getKey({ ...data }, photo), "key-1");
  assert.equal(getKey({ ...data, object_name: "phone" }, photo), "key-2");
  assert.equal(getKey({ ...data, object_name: "phone" }, new File(["abc"], "same.jpg", { type: "image/jpeg" })), "key-3");
  assert.equal(getKey({ ...data, object_name: "phone" }, null), "key-4");
  assert.equal(getKey({ ...data, object_name: "phone" }, null), "key-4");
});

test("request keys use a secure UUID source, with a secure fallback", () => {
  assert.equal(secureSubmissionKey({ randomUUID: () => "secure-random-uuid" }), "secure-random-uuid");
  const fallback = secureSubmissionKey({ getRandomValues: (bytes) => bytes.fill(0xab) });
  assert.equal(fallback, "abababab-abab-4bab-abab-abababababab");
  assert.throws(() => secureSubmissionKey(null), /Secure request IDs are unavailable/);
});
