import { useEffect, useState } from "react";
import { snapshotUrl } from "../api";

const MAX_BYTES = 8 * 1024 * 1024;
const ALLOWED_TYPES = ["image/jpeg", "image/png", "image/webp"];

export default function SnapshotPicker({ file, onChange, existingPath, remove, onRemoveChange, onValidityChange, disabled = false }) {
  const [preview, setPreview] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!file) { setPreview(""); return; }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  function selectFile(event) {
    const selected = event.target.files?.[0];
    event.target.value = "";
    if (!selected) return;
    if (!ALLOWED_TYPES.includes(selected.type)) {
      onChange(null);
      onValidityChange?.(false);
      setError("Choose a JPEG, PNG, or WebP image.");
      return;
    }
    if (!selected.size || selected.size > MAX_BYTES) {
      onChange(null);
      onValidityChange?.(false);
      setError("Choose a non-empty image of 8 MiB or smaller.");
      return;
    }
    setError("");
    onValidityChange?.(true);
    onChange(selected);
    onRemoveChange?.(false);
  }

  return (
    <div className="form-group snapshot-picker">
      <span className="snapshot-label">Snapshot (optional)</span>
      <span className="field-hint">Choose an image or take a photo. It is stored locally with your record; no automatic recognition is performed. JPEG, PNG or WebP, up to 8 MiB.</span>
      <div className="snapshot-actions">
        <label className="file-button">Choose image<input type="file" accept="image/jpeg,image/png,image/webp" onChange={selectFile} disabled={disabled} /></label>
        <label className="file-button">Take photo<input type="file" accept="image/jpeg,image/png,image/webp" capture="environment" onChange={selectFile} disabled={disabled} /></label>
      </div>
      {error && <span className="snapshot-error" role="alert">{error}</span>}
      {error && <button type="button" className="secondary-button" disabled={disabled} onClick={() => { setError(""); onValidityChange?.(true); }}>Continue without new image</button>}
      {(preview || (existingPath && !remove)) && <img className="snapshot-preview" src={preview || snapshotUrl(existingPath, true)} alt={preview ? "Selected snapshot preview" : "Current snapshot"} decoding="async" />}
      {file && <button type="button" className="secondary-button" disabled={disabled} onClick={() => { onChange(null); setError(""); onValidityChange?.(true); }}>Clear selected image</button>}
      {existingPath && !file && <label className="snapshot-remove"><input type="checkbox" checked={remove} disabled={disabled} onChange={(event) => onRemoveChange(event.target.checked)} /> Remove current snapshot when saving</label>}
    </div>
  );
}
