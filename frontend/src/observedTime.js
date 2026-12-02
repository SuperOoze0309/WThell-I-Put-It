// A datetime-local value is interpreted in the browser/device's local time zone.
const pad = (value, width = 2) => String(value).padStart(width, "0");

export function observedTimeForInput(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return `${pad(date.getFullYear(), 4)}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}.${pad(date.getMilliseconds(), 3)}`;
}

export function formatUtcOffset(offsetMinutes) {
  const minutesEast = -offsetMinutes;
  return `UTC${minutesEast < 0 ? "-" : "+"}${pad(Math.floor(Math.abs(minutesEast) / 60))}:${pad(Math.abs(minutesEast) % 60)}`;
}

export function observedTimeOptions(value) {
  if (!value) return [];
  const parts = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,3}))?)?$/.exec(value);
  if (!parts) throw new Error("Enter a valid observation time in your local time zone.");
  const date = new Date(value);
  const expected = [Number(parts[1]), Number(parts[2]), Number(parts[3]), Number(parts[4]), Number(parts[5]), Number(parts[6] || 0), Number((parts[7] || "").padEnd(3, "0"))];
  const actual = [date.getFullYear(), date.getMonth() + 1, date.getDate(), date.getHours(), date.getMinutes(), date.getSeconds(), date.getMilliseconds()];
  if (Number.isNaN(date.getTime()) || expected.some((part, index) => part !== actual[index])) {
    throw new Error("Enter a valid local observation time. For a daylight saving gap, choose a time before or after the clock change.");
  }
  // A wall time can occur twice when clocks move back. Sampling nearby
  // offsets and round-tripping each candidate supports non-hour changes too.
  const base = date.getTime();
  const baseOffset = date.getTimezoneOffset();
  const offsets = new Set([baseOffset]);
  for (let hours = -48; hours <= 48; hours += 3) {
    const offset = new Date(base + hours * 3600000).getTimezoneOffset();
    if (Number.isFinite(offset)) offsets.add(offset);
  }
  const options = [];
  for (const offset of offsets) {
    const candidate = new Date(base + (offset - baseOffset) * 60000);
    const fields = [candidate.getFullYear(), candidate.getMonth() + 1, candidate.getDate(), candidate.getHours(), candidate.getMinutes(), candidate.getSeconds(), candidate.getMilliseconds()];
    if (candidate.getTimezoneOffset() === offset && expected.every((part, index) => part === fields[index])) {
      options.push({ offset, utc: candidate.toISOString() });
    }
  }
  return options.sort((a, b) => a.utc.localeCompare(b.utc));
}

export function observedTimeToUtc(value, preferredOffset = null) {
  if (!value) return null;
  const options = observedTimeOptions(value);
  const selected = options.find((option) => option.offset === preferredOffset) || options[0];
  if (!selected) throw new Error("Enter a valid observation time in your local time zone.");
  return selected.utc;
}

export function displayObservedTime(value) {
  if (!value) return "Not provided";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Unavailable" : `${date.toLocaleString()} (${formatUtcOffset(date.getTimezoneOffset())})`;
}
