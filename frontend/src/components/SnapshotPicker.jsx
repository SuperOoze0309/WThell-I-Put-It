import { lazy, Suspense, useEffect, useState } from "react";
import { snapshotUrl } from "../api";

const CameraCapture = lazy(() => import("./CameraCapture"));
const MAX_BYTES = 8 * 1024 * 1024;
const ALLOWED_TYPES = ["image/jpeg", "image/png", "image/webp"];

export default function SnapshotPicker({ file, onChange, existingPath, remove, onRemoveChange, onValidityChange, disabled = false }) {
  const [preview, setPreview] = useState("");
  const [error, setError] = useState("");
  const [cameraOpen, setCameraOpen] = useState(false);

  useEffect(() => {
    if (!file) { setPreview(""); return; }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  useEffect(() => {
    if (disabled) setCameraOpen(false);
  }, [disabled]);

  function selectFile(event) {
    const selected = event.target.files?.[0];
    event.target.value = "";
    if (!selected) return;
    usePhoto(selected);
  }

  function usePhoto(selected, capturedAt = null) {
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
    onChange(selected, capturedAt);
    onRemoveChange?.(false);
  }

  function capturePhoto(photo, capturedAt) {
    setCameraOpen(false);
    usePhoto(photo, capturedAt);
  }

  return (
    <div className="form-group snapshot-picker">
      <span className="snapshot-label">Snapshot (optional)</span>
      <span className="field-hint">JPEG, PNG or WebP up to 8 MiB. Photos are stored locally with your record.</span>
      <div className="snapshot-actions">
        <label className="file-button">Choose image<input type="file" accept="image/jpeg,image/png,image/webp" onClick={() => setCameraOpen(false)} onChange={selectFile} disabled={disabled} /></label>
        <button type="button" className="secondary-button" onClick={() => setCameraOpen(true)} disabled={disabled || cameraOpen}>Open camera</button>
        <label className="file-button device-camera-picker">Use device camera<input type="file" accept="image/jpeg,image/png,image/webp" capture="environment" onClick={() => setCameraOpen(false)} onChange={selectFile} disabled={disabled} /></label>
      </div>
      {cameraOpen && !disabled && (
        <Suspense fallback={<div className="camera-actions"><span role="status">Loading camera controls...</span><button type="button" className="secondary-button" onClick={() => setCameraOpen(false)}>Cancel</button></div>}>
          <CameraCapture onCapture={capturePhoto} onCancel={() => setCameraOpen(false)} />
        </Suspense>
      )}
      {error && <span className="snapshot-error" role="alert">{error}</span>}
      {error && <button type="button" className="secondary-button" disabled={disabled} onClick={() => { setError(""); onValidityChange?.(true); }}>Continue without new image</button>}
      {!cameraOpen && (preview || (existingPath && !remove)) && <img className="snapshot-preview" src={preview || snapshotUrl(existingPath, true)} alt={preview ? "Selected snapshot preview" : "Current snapshot"} decoding="async" />}
      {file && <button type="button" className="secondary-button" disabled={disabled} onClick={() => { onChange(null); setError(""); onValidityChange?.(true); }}>Clear selected image</button>}
      {existingPath && !file && <label className="snapshot-remove"><input type="checkbox" checked={remove} disabled={disabled} onChange={(event) => onRemoveChange(event.target.checked)} /> Remove current snapshot when saving</label>}
    </div>
  );
}
