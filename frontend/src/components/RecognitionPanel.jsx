import { useEffect, useRef, useState } from "react";
import { fetchRecognitionCapabilities, recognizeSnapshot } from "../api";

const MODES = [
  { key: "objects", label: "Object recognition" },
  { key: "ocr", label: "Text recognition (OCR)" },
];

function describe(capability) {
  if (capability.status === "ready") return `Adapter registered${capability.provider ? ` · ${capability.provider}` : ""}`;
  if (capability.status === "unavailable") return "Configured provider is unavailable.";
  return "No provider configured.";
}

function score(value) {
  return typeof value === "number" ? ` · ${(value * 100).toFixed(0)}%` : "";
}

export default function RecognitionPanel({ id, snapshotPath }) {
  const hasSnapshot = !!snapshotPath;
  const [capabilities, setCapabilities] = useState(null);
  const [results, setResults] = useState({});
  const [running, setRunning] = useState("");
  const [error, setError] = useState("");
  const active = useRef(false);

  useEffect(() => {
    active.current = true;
    fetchRecognitionCapabilities()
      .then((data) => { if (active.current) setCapabilities(data); })
      .catch((err) => { if (active.current) setError(err.message); });
    return () => { active.current = false; };
  }, []);

  async function run(key) {
    if (running || !hasSnapshot || capabilities?.[key]?.status !== "ready") return;
    setRunning(key);
    setError("");
    setResults((current) => ({ ...current, [key]: null }));
    try {
      const result = await recognizeSnapshot(id, key);
      if (result.snapshot !== snapshotPath) throw new Error("The snapshot has changed. Refresh the record before running recognition again.");
      if (active.current) setResults((current) => ({ ...current, [key]: result }));
    } catch (err) {
      if (active.current) setError(err.message);
    } finally {
      if (active.current) setRunning("");
    }
  }

  return (
    <section className="recognition-panel" aria-labelledby="recognition-heading">
      <h3 id="recognition-heading">Image recognition</h3>
      <p className="field-hint">Object recognition and OCR use separate local providers. Text results are temporary suggestions and do not change this record; location boxes are not displayed yet.</p>
      {!hasSnapshot && <p className="field-hint">Add a snapshot before running recognition.</p>}
      {!capabilities && !error && <p className="field-hint" role="status">Checking recognition providers...</p>}
      {error && <div className="error-message" role="alert">{error}</div>}
      {capabilities && MODES.map(({ key, label }) => {
        const capability = capabilities[key] || { status: "not_configured" };
        const result = results[key];
        return <div className="recognition-mode" key={key}>
          <div className="recognition-mode-title"><strong>{label}</strong><span className="field-hint">{describe(capability)}</span></div>
          <button type="button" className="secondary-button" disabled={!hasSnapshot || !!running || capability.status !== "ready"} onClick={() => run(key)}>{running === key ? "Recognizing..." : `Run ${label}`}</button>
          {result && key === "ocr" && <div className="recognition-result" role="status">
            <strong>Recognized text</strong>
            {result.text && <p>{result.text}</p>}
            {result.regions?.length > 0 && <ul>{result.regions.map((region, index) => <li key={index}>{region.text}{score(region.confidence)}</li>)}</ul>}
            {!result.text && !result.regions?.length && <p>No text found.</p>}
          </div>}
          {result && key === "objects" && <div className="recognition-result" role="status"><strong>Suggested objects</strong>{result.detections?.length ? <ul>{result.detections.map((item, index) => <li key={index}>{item.label}{score(item.confidence)}</li>)}</ul> : <p>No objects found.</p>}</div>}
        </div>;
      })}
    </section>
  );
}
