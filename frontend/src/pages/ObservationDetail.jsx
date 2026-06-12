import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { fetchObservation } from "../api";

function confClass(confidence) {
  if (confidence >= 0.8) return "conf-high";
  if (confidence >= 0.5) return "conf-medium";
  return "conf-low";
}

export default function ObservationDetail() {
  const { id } = useParams();
  const [obs, setObs] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchObservation(id)
      .then(setObs)
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [id]);

  if (loading) return <div className="loading">Loading...</div>;
  if (!obs) return <div className="no-results">Observation not found.</div>;

  const hasBbox =
    obs.bbox != null &&
    obs.bbox.x != null &&
    obs.bbox.y != null &&
    obs.bbox.w != null &&
    obs.bbox.h != null;

  return (
    <div>
      <h2 className="page-title">
        <Link to="/search" style={{ marginRight: "0.5rem" }}>&larr;</Link>
        {obs.object_name}
      </h2>

      <div className="detail-card">
        <div className="card">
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
            <span>Last seen: {obs.timestamp}</span>
            <span>Camera: {obs.camera_id}</span>
          </div>

          <div className="card-location" style={{ fontSize: "1.1rem", marginTop: "0.75rem" }}>
            <strong>Location:</strong> {obs.location_hint}
          </div>

          {obs.notes && (
            <div className="card-note" style={{ marginTop: "0.5rem" }}>
              "{obs.notes}"
            </div>
          )}

          {/* snapshot / image area */}
          {obs.image_path ? (
            <div className="bbox-overlay" style={{ marginTop: "1rem" }}>
              <img
                src={`/api/snapshots/${obs.image_path}`}
                alt={obs.object_name}
                style={{ width: "100%", borderRadius: "var(--radius)" }}
              />
              {hasBbox && (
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
        </div>
      </div>
    </div>
  );
}
