import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { createObservation, createObservationWithSnapshot } from "../api";
import SnapshotPicker from "../components/SnapshotPicker";
import ObservedTimeInput from "../components/ObservedTimeInput";
import { observedTimeForInput, observedTimeToUtc } from "../observedTime";
import { createSubmissionKeyCache } from "../submissionKey";

export default function AddObservation() {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [location, setLocation] = useState("");
  const [notes, setNotes] = useState("");
  const [confidence, setConfidence] = useState("0.5");
  const [observedAt, setObservedAt] = useState("");
  const [observedOffset, setObservedOffset] = useState(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [snapshot, setSnapshot] = useState(null);
  const [snapshotValid, setSnapshotValid] = useState(true);
  const inFlight = useRef(false);
  const submissionKey = useRef(null);
  if (!submissionKey.current) submissionKey.current = createSubmissionKeyCache();

  function changeSnapshot(file, capturedAt) {
    setSnapshot(file);
    if (capturedAt && !observedAt) {
      setObservedAt(observedTimeForInput(capturedAt));
      setObservedOffset(capturedAt.getTimezoneOffset());
    }
  }

  async function submit(e) {
    e.preventDefault();
    if (inFlight.current || saving || !snapshotValid) return;
    if (!name.trim() || !location.trim()) {
      setError("Enter an object name and location.");
      return;
    }
    let observedUtc;
    try { observedUtc = observedTimeToUtc(observedAt, observedOffset); }
    catch (err) { setError(err.message); return; }
    inFlight.current = true;
    setError("");
    setSaving(true);
    try {
      const data = {
        object_name: name.trim(), location_hint: location.trim(), notes: notes.trim(),
        confidence: Number(confidence), camera_id: "manual_web", observed_at: observedUtc,
      };
      const key = submissionKey.current(data, snapshot);
      const observation = snapshot ? await createObservationWithSnapshot(data, snapshot, key) : await createObservation(data, key);
      navigate(`/observation/${observation.id}`);
    } catch (err) {
      setError(err.message);
      setSaving(false);
    } finally {
      inFlight.current = false;
    }
  }

  return (
    <div>
      <h2 className="page-title">Add an observation</h2>
      <p className="form-intro">Record where you saw an item. The recording time is saved automatically.</p>
      <form onSubmit={submit} className="settings-form">
        <div className="form-group">
          <label htmlFor="object-name">Object name</label>
          <input id="object-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Keys" maxLength={200} required />
        </div>
        <div className="form-group">
          <label htmlFor="location">Location</label>
          <input id="location" value={location} onChange={(e) => setLocation(e.target.value)} placeholder="Entry table" maxLength={1000} required />
        </div>
        <div className="form-group">
          <label htmlFor="notes">Notes (optional)</label>
          <textarea id="notes" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Next to the plant" rows="3" maxLength={4000} />
        </div>
        <div className="form-group">
          <label htmlFor="confidence">Confidence (0 to 1)</label>
          <input id="confidence" type="number" min="0" max="1" step="0.01" required aria-describedby="confidence-hint" value={confidence} onChange={(e) => setConfidence(e.target.value)} />
          <span id="confidence-hint" className="field-hint">Your estimate of how confident you are in this observation.</span>
        </div>
        <ObservedTimeInput id="observed-at" value={observedAt} onChange={setObservedAt} offset={observedOffset} onOffsetChange={setObservedOffset} hint="Uses this device's local time zone. Leave blank if you are unsure." />
        <SnapshotPicker file={snapshot} onChange={changeSnapshot} onValidityChange={setSnapshotValid} disabled={saving} />
        {error && <div className="error-message" role="alert">{error}</div>}
        <button disabled={saving || !snapshotValid}>{saving ? "Saving..." : "Save observation"}</button>
      </form>
    </div>
  );
}
