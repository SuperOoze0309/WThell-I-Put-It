import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { fetchObservation } from "../api";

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
    obs.bbox_x != null &&
    obs.bbox_y != null &&
    obs.bbox_w != null &&
    obs.bbox_h != null;

  return (
    <div>
      <h2 className="page-title">
        <Link to="/search" style={{ marginRight: "0.5rem" }}>&larr;</Link>
        {obs.object}
      </h2>

      <div className="detail-card">
        <div className="card">
          <div className="card-meta">
            <span>Last seen: {obs.timestamp}</span>
            <span className={`conf-badge ${obs.confidence >= 0.8 ? "conf-high" : obs.confidence >= 0.5 ? "conf-medium" : "conf-low"}`}>
              {(obs.confidence * 100).toFixed(0)}%
            </span>
          </div>

          <div className="card-location" style={{ fontSize: "1.1rem", marginTop: "0.75rem" }}>
            <strong>Location:</strong> {obs.location}
          </div>
          <div className="card-meta">
            <span>Source: {obs.source}</span>
          </div>
          {obs.note && (
            <div className="card-note" style={{ marginTop: "0.5rem" }}>
              Note: "{obs.note}"
            </div>
          )}

          {/* snapshot / image area */}
          {obs.snapshot_path ? (
            <div className="bbox-overlay" style={{ marginTop: "1rem" }}>
              <img
                src={`/api/snapshots/${obs.snapshot_path}`}
                alt={obs.object}
                style={{ width: "100%", borderRadius: "var(--radius)" }}
              />
              {hasBbox && (
                <div
                  className="bbox-rect"
                  style={{
                    left: `${obs.bbox_x * 100}%`,
                    top: `${obs.bbox_y * 100}%`,
                    width: `${obs.bbox_w * 100}%`,
                    height: `${obs.bbox_h * 100}%`,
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
              Bounding box: ({obs.bbox_x}, {obs.bbox_y}) {obs.bbox_w}&times;{obs.bbox_h}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
