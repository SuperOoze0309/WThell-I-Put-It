import { useEffect, useState } from "react";
import { fetchSettings, updateSettings } from "../api";

export default function Settings() {
  const [settings, setSettings] = useState(null);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchSettings().then(setSettings).catch((err) => setError(err.message));
  }, []);

  if (!settings) return error ? <div className="error-message" role="alert">{error}</div> : <div className="loading">Loading...</div>;

  async function handleSave(e) {
    e.preventDefault();
    setSaving(true);
    setSaved(false);
    setError("");
    try {
      await updateSettings(settings);
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  function setField(key, value) {
    setSettings((prev) => ({ ...prev, [key]: value }));
  }

  return (
    <div>
      <h2 className="page-title">Settings</h2>
      <p className="form-intro">These values are saved for future use. Automatic camera capture, confidence filtering, and automatic data retention are not implemented yet. You can manually attach a photo to an observation.</p>

      <form onSubmit={handleSave} className="settings-form">
        <div className="form-group">
          <label htmlFor="camera-source">Camera Source (path or device ID)</label>
          <input
            id="camera-source"
            type="text"
            value={settings.camera_source || ""}
            onChange={(e) => setField("camera_source", e.target.value)}
            placeholder="/dev/video0 or USB camera ID"
          />
        </div>

        <div className="form-group">
          <label htmlFor="min-confidence">Minimum Confidence Threshold (0.0 &ndash; 1.0)</label>
          <input
            id="min-confidence"
            type="number"
            step="0.05"
            min="0"
            max="1"
            value={settings.min_confidence ?? "0.5"}
            onChange={(e) => setField("min_confidence", e.target.value)}
          />
        </div>

        <div className="form-group">
          <label htmlFor="retention-days">Data Retention (days)</label>
          <input
            id="retention-days"
            type="number"
            min="1"
            max="365"
            value={settings.retention_days ?? "90"}
            onChange={(e) => setField("retention_days", e.target.value)}
          />
        </div>

        {error && <div className="error-message" role="alert">{error}</div>}
        <button type="submit" disabled={saving}>
          {saving ? "Saving..." : "Save Settings"}
        </button>
        {saved && <span className="save-msg">Settings saved.</span>}
      </form>
    </div>
  );
}
