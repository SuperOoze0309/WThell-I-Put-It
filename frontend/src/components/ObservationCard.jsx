import { Link } from "react-router-dom";
import { movementSummary } from "../movement";

function confClass(confidence) {
  if (confidence >= 0.8) return "conf-high";
  if (confidence >= 0.5) return "conf-medium";
  return "conf-low";
}

const STATUS_LABELS = {
  observed: "observed",
  uncertain: "uncertain",
  missing: "missing",
};

export default function ObservationCard({ observation, showLink = true }) {
  if (!observation) return null;

  const {
    id,
    object_name,
    object_type,
    location_hint,
    timestamp,
    confidence,
    camera_id,
    status,
    notes,
  } = observation;

  const statusLabel = STATUS_LABELS[status] || status;
  const movement = movementSummary(observation.movement);

  return (
    <div className="card">
      <div className="card-object">
        {showLink ? <Link to={`/observation/${id}`}>{object_name}</Link> : object_name}
        <span style={{ fontSize: "0.75rem", color: "var(--muted)", marginLeft: "0.5rem" }}>
          {object_type}
        </span>
      </div>
      <div className="card-location">@ {location_hint}</div>
      {movement && <p className="card-movement">Movement: {movement.from} → {movement.to}</p>}
      <div className="card-meta">
        <span className={`conf-badge ${confClass(confidence)}`}>
          {(confidence * 100).toFixed(0)}%
        </span>
        <span>{camera_id}</span>
        <span>Recorded: {timestamp}</span>
        {status !== "observed" && (
          <span style={{ color: "var(--orange)" }}>{statusLabel}</span>
        )}
      </div>
      {notes && <div className="card-note">"{notes}"</div>}
    </div>
  );
}
