import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { createObservation } from "../api";

export default function AddObservation() {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [location, setLocation] = useState("");
  const [notes, setNotes] = useState("");
  const [confidence, setConfidence] = useState("0.5");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function submit(e) {
    e.preventDefault();
    if (!name.trim() || !location.trim()) {
      setError("Enter an object name and location.");
      return;
    }
    setError("");
    setSaving(true);
    try {
      const observation = await createObservation({
        object_name: name.trim(), location_hint: location.trim(), notes: notes.trim(),
        confidence: Number(confidence), camera_id: "manual_web",
      });
      navigate(`/observation/${observation.id}`);
    } catch (err) {
      setError(err.message);
      setSaving(false);
    }
  }

  return (
    <div>
      <h2 className="page-title">Add an observation</h2>
      <p className="form-intro">Record where you last saw an item. This is a manual entry; no camera is required.</p>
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
        {error && <div className="error-message" role="alert">{error}</div>}
        <button disabled={saving}>{saving ? "Saving..." : "Save observation"}</button>
      </form>
    </div>
  );
}
