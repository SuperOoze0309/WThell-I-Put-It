import { formatUtcOffset, observedTimeOptions } from "../observedTime";

export function timeOptions(value) {
  try { return observedTimeOptions(value); } catch { return []; }
}

export default function ObservedTimeInput({ id, value, onChange, offset, onOffsetChange, hint }) {
  const options = timeOptions(value);
  const selected = options.find((option) => option.offset === offset) || options[0];
  return <div className="form-group">
    <label htmlFor={id}>When did you see it? (optional)</label>
    <input id={id} type="datetime-local" step="0.001" value={value} onChange={(e) => onChange(e.target.value)} aria-describedby={`${id}-hint`} />
    <span id={`${id}-hint`} className="field-hint">{hint}</span>
    {options.length > 1 && <>
      <label htmlFor={`${id}-offset`}>Choose the UTC offset for this repeated time</label>
      <select id={`${id}-offset`} value={selected.offset} onChange={(e) => onOffsetChange(Number(e.target.value))}>
        {options.map((option, index) => <option key={option.utc} value={option.offset}>{formatUtcOffset(option.offset)} ({index === 0 ? "first" : "second"} occurrence)</option>)}
      </select>
    </>}
  </div>;
}
