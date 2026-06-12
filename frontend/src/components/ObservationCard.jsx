import { Link } from "react-router-dom";

function confClass(confidence) {
  if (confidence >= 0.8) return "conf-high";
  if (confidence >= 0.5) return "conf-medium";
  return "conf-low";
}

export default function ObservationCard({ observation, showLink = true }) {
  if (!observation) return null;

  const {
    id,
    object,
    location,
    timestamp,
    confidence,
    source,
    note,
    snapshot_path,
  } = observation;

  return (
    <div className="card">
      <div className="card-object">
        {showLink ? <Link to={`/observation/${id}`}>{object}</Link> : object}
      </div>
      <div className="card-location">@ {location}</div>
      <div className="card-meta">
        <span className={`conf-badge ${confClass(confidence)}`}>
          {(confidence * 100).toFixed(0)}%
        </span>
        <span>{source}</span>
        <span>{timestamp}</span>
      </div>
      {note && <div className="card-note">"{note}"</div>}
    </div>
  );
}
