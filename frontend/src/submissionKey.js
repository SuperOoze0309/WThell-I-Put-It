// Keep the key in the form instance only. A reopened form starts a new operation.
export function secureSubmissionKey(secureCrypto = globalThis.crypto) {
  if (typeof secureCrypto?.randomUUID === "function") return secureCrypto.randomUUID();
  if (typeof secureCrypto?.getRandomValues !== "function") {
    throw new Error("Secure request IDs are unavailable. Open Where on localhost in a supported browser.");
  }
  const bytes = new Uint8Array(16);
  secureCrypto.getRandomValues(bytes);
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export function createSubmissionKeyCache(generate = secureSubmissionKey) {
  let previous = null;
  return (data, photo) => {
    const payload = JSON.stringify(data);
    const file = photo || null;
    if (!previous || previous.payload !== payload || previous.file !== file) {
      previous = { payload, file, key: generate() };
    }
    return previous.key;
  };
}
