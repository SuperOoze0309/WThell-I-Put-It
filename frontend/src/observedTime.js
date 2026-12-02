// A datetime-local value is interpreted in the browser/device's local time zone.
const pad = (value, width = 2) => String(value).padStart(width, "0");

export function observedTimeForInput(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return `${pad(date.getFullYear(), 4)}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}.${pad(date.getMilliseconds(), 3)}`;
}

export function observedTimeToUtc(value) {
  if (!value) return null;
  const parts = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,3}))?)?$/.exec(value);
  if (!parts) throw new Error("Enter a valid observation time in your local time zone.");
  const date = new Date(value);
  const expected = [Number(parts[1]), Number(parts[2]), Number(parts[3]), Number(parts[4]), Number(parts[5]), Number(parts[6] || 0), Number((parts[7] || "").padEnd(3, "0"))];
  const actual = [date.getFullYear(), date.getMonth() + 1, date.getDate(), date.getHours(), date.getMinutes(), date.getSeconds(), date.getMilliseconds()];
  if (Number.isNaN(date.getTime()) || expected.some((part, index) => part !== actual[index])) {
    throw new Error("Enter a valid local observation time; times skipped by daylight saving cannot be used.");
  }
  return date.toISOString();
}

export function displayObservedTime(value) {
  if (!value) return "Not provided";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Unavailable" : date.toLocaleString();
}
