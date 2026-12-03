import { useEffect, useState } from "react";
import { useParams, Link, useNavigate, useLocation } from "react-router-dom";
import { deleteObservation, fetchObservation, updateObservation, uploadSnapshot, removeSnapshot, snapshotUrl } from "../api";
import SnapshotPicker from "../components/SnapshotPicker";
import RecognitionPanel from "../components/RecognitionPanel";
import ObservedTimeInput, { timeOptions } from "../components/ObservedTimeInput";
import { displayObservedTime, observedTimeForInput, observedTimeToUtc } from "../observedTime";
import { movementSummary } from "../movement";

function confClass(confidence) {
  if (confidence >= 0.8) return "conf-high";
  if (confidence >= 0.5) return "conf-medium";
  return "conf-low";
}

export default function ObservationDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const routeLocation = useLocation();
  const [obs, setObs] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(null);
  const [saving, setSaving] = useState(false);
  const [snapshot, setSnapshot] = useState(null);
  const [snapshotValid, setSnapshotValid] = useState(true);
  const [removePhoto, setRemovePhoto] = useState(false);
  const [notice, setNotice] = useState(routeLocation.state?.snapshotError || "");
  const [failedPreview, setFailedPreview] = useState(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setObs(null);
    setError("");
    setEditing(false);
    setSnapshot(null);
    setSnapshotValid(true);
    setRemovePhoto(false);
    setFailedPreview(null);
    setNotice(routeLocation.state?.snapshotError || "");
    fetchObservation(id)
      .then((value) => { if (active) setObs(value); })
      .catch((err) => { if (active) setError(err.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [id]);

  if (loading) return <div className="loading">Loading...</div>;
  if (!obs) return <div className="error-message" role="alert">{error || "Observation not found."}</div>;

  function startEditing() {
    const observedAt = observedTimeForInput(obs.observed_at);
    const offset = obs.observed_at ? new Date(obs.observed_at).getTimezoneOffset() : null;
    setDraft({ object_name: obs.object_name, location_hint: obs.location_hint, notes: obs.notes || "", confidence: String(obs.confidence), observedAt, originalObservedAt: observedAt, observedOffset: offset, originalObservedOffset: offset });
    setError("");
    setSnapshot(null);
    setSnapshotValid(true);
    setRemovePhoto(false);
    setNotice("");
    setEditing(true);
  }

  async function handleSave(e) {
    e.preventDefault();
    if (saving || !snapshotValid) return;
    if (!draft.object_name.trim() || !draft.location_hint.trim()) {
      setError("Enter an object name and location.");
      return;
    }
    const changes = {
      object_name: draft.object_name.trim(), location_hint: draft.location_hint.trim(),
      notes: draft.notes.trim(), confidence: Number(draft.confidence),
    };
    const options = timeOptions(draft.observedAt);
    const selectedOffset = (options.find((option) => option.offset === draft.observedOffset) || options[0])?.offset;
    if (draft.observedAt !== draft.originalObservedAt || (options.length > 1 && selectedOffset !== draft.originalObservedOffset)) {
      try { changes.observed_at = observedTimeToUtc(draft.observedAt, selectedOffset); }
      catch (err) { setError(err.message); return; }
    }
    setSaving(true);
    setError("");
    try {
      let updated = await updateObservation(id, changes);
      setObs(updated);
      try {
        if (snapshot) updated = await uploadSnapshot(id, snapshot);
        else if (removePhoto) updated = await removeSnapshot(id);
      } catch (err) {
        setError(`Text changes were saved, but we could not confirm the photo change: ${err.message} Reload this record and check the photo before retrying.`);
        return;
      }
      setObs(updated);
      setEditing(false);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete() {
    if (!window.confirm(`Delete this observation of ${obs.object_name} at ${obs.location_hint}? This cannot be undone.`)) return;
    setDeleting(true);
    setError("");
    try {
      await deleteObservation(id);
      navigate("/");
    } catch (err) {
      setError(err.message);
      setDeleting(false);
    }
  }

  const hasBbox =
    obs.bbox != null &&
    obs.bbox.x != null &&
    obs.bbox.y != null &&
    obs.bbox.w != null &&
    obs.bbox.h != null;
  const previewFailed = failedPreview === obs.image_path;
  const movement = movementSummary(obs.movement);

  return (
    <div>
      <h2 className="page-title">
        <Link to="/" aria-label="Back to observations" style={{ marginRight: "0.5rem" }}>&larr;</Link>
        {obs.object_name}
      </h2>

      <div className="detail-card">
        <div className="card">
          {editing ? (
            <form onSubmit={handleSave} className="settings-form">
              <div className="form-group">
                <label htmlFor="edit-name">Object name</label>
                <input id="edit-name" required maxLength={200} value={draft.object_name} onChange={(e) => setDraft({ ...draft, object_name: e.target.value })} />
              </div>
              <div className="form-group">
                <label htmlFor="edit-location">Location</label>
                <input id="edit-location" required maxLength={1000} value={draft.location_hint} onChange={(e) => setDraft({ ...draft, location_hint: e.target.value })} />
              </div>
              <div className="form-group">
                <label htmlFor="edit-notes">Notes (optional)</label>
                <textarea id="edit-notes" rows="3" maxLength={4000} value={draft.notes} onChange={(e) => setDraft({ ...draft, notes: e.target.value })} />
              </div>
              <div className="form-group">
                <label htmlFor="edit-confidence">Confidence (0 to 1)</label>
                <input id="edit-confidence" type="number" min="0" max="1" step="0.01" required value={draft.confidence} onChange={(e) => setDraft({ ...draft, confidence: e.target.value })} />
              </div>
              <ObservedTimeInput id="edit-observed-at" value={draft.observedAt} onChange={(value) => setDraft({ ...draft, observedAt: value })} offset={draft.observedOffset} onOffsetChange={(offset) => setDraft({ ...draft, observedOffset: offset })} hint="Uses this device's local time zone. Clear it if the time is unknown." />
              <SnapshotPicker file={snapshot} onChange={setSnapshot} existingPath={obs.image_path} remove={removePhoto} onRemoveChange={setRemovePhoto} onValidityChange={setSnapshotValid} disabled={saving} />
              {error && <div className="error-message" role="alert">{error}</div>}
              <div className="action-row">
                <button type="submit" disabled={saving || !snapshotValid}>{saving ? "Saving..." : "Save changes"}</button>
                <button type="button" className="secondary-button" disabled={saving} onClick={() => { setEditing(false); setError(""); }}>Cancel</button>
              </div>
            </form>
          ) : <>
          <div className="card-meta" style={{ gap: "0.75rem" }}>
            <span style={{ color: "var(--muted)" }}>{obs.object_type}</span>
            <span className={`conf-badge ${confClass(obs.confidence)}`}>
              {(obs.confidence * 100).toFixed(0)}%
            </span>
            <span style={obs.status !== "observed" ? { color: "var(--orange)" } : {}}>
              {obs.status}
            </span>
          </div>

          <div className="card-meta" style={{ marginTop: "0.3rem" }}>
            <span>Observed (local time): {displayObservedTime(obs.observed_at)}</span>
            <span>Recorded: {obs.timestamp}</span>
            <span>Camera: {obs.camera_id}</span>
          </div>

          <div className="card-location" style={{ fontSize: "1.1rem", marginTop: "0.75rem" }}>
            <strong>Location:</strong> {obs.location_hint}
          </div>

          {movement && <section className="movement-detail" aria-labelledby="movement-heading">
            <h3 id="movement-heading">Movement</h3>
            <dl>
              <div><dt>From</dt><dd>{movement.from}</dd></div>
              <div><dt>To</dt><dd>{movement.to}</dd></div>
              {movement.samples !== null && <div><dt>Analyzed frames</dt><dd>{movement.samples}</dd></div>}
            </dl>
          </section>}

          {obs.notes && (
            <div className="card-note" style={{ marginTop: "0.5rem" }}>
              "{obs.notes}"
            </div>
          )}

          {/* snapshot / image area */}
          {obs.image_path ? (
            <div className="detail-snapshot">
              <div className="bbox-overlay">
                {previewFailed ? <p className="field-hint">Photo preview unavailable.</p> : (
                  <img
                    src={snapshotUrl(obs.image_path, true)}
                    alt={obs.object_name}
                    decoding="async"
                    onError={() => setFailedPreview(obs.image_path)}
                  />
                )}
                {!previewFailed && hasBbox && (
                  <div
                    className="bbox-rect"
                    style={{
                      left: `${obs.bbox.x * 100}%`,
                      top: `${obs.bbox.y * 100}%`,
                      width: `${obs.bbox.w * 100}%`,
                      height: `${obs.bbox.h * 100}%`,
                    }}
                  />
                )}
              </div>
              <a href={snapshotUrl(obs.image_path)} target="_blank" rel="noreferrer">Open full-resolution photo</a>
            </div>
          ) : (
            <div className="image-placeholder">
              No snapshot available for this observation.
            </div>
          )}

          {hasBbox && (
            <div style={{ marginTop: "0.5rem", fontSize: "0.8rem", color: "var(--muted)" }}>
              Bbox: ({obs.bbox.x.toFixed(2)}, {obs.bbox.y.toFixed(2)}){" "}
              {obs.bbox.w.toFixed(2)}&times;{obs.bbox.h.toFixed(2)}
            </div>
          )}
          <RecognitionPanel key={`${id}:${obs.image_path}`} id={id} snapshotPath={obs.image_path} />
          {notice && <div className="error-message" role="alert">{notice}</div>}
          {error && <div className="error-message" role="alert">{error}</div>}
          <div className="action-row">
          <button className="secondary-button" type="button" onClick={startEditing} disabled={deleting}>Edit observation</button>
          <button className="delete-button" type="button" onClick={handleDelete} disabled={deleting}>
            {deleting ? "Deleting..." : "Delete observation"}
          </button>
          </div>
          </>}
        </div>
      </div>
    </div>
  );
}
