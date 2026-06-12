import { useEffect, useState } from "react";
import { fetchObservations, fetchStats } from "../api";
import ObservationCard from "../components/ObservationCard";

export default function Dashboard() {
  const [obs, setObs] = useState([]);
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([fetchObservations(30, 0), fetchStats()])
      .then(([observations, s]) => {
        setObs(observations);
        setStats(s);
      })
      .catch(console.error)
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <div className="loading">Loading...</div>;

  return (
    <div>
      <h2 className="page-title">Recent Observations</h2>

      {stats && (
        <div className="stats-bar">
          <div className="stat-item">
            <span className="stat-value">{stats.total}</span>
            <span className="stat-label">total observations</span>
          </div>
          <div className="stat-item">
            <span className="stat-value">{stats.unique_objects}</span>
            <span className="stat-label">unique objects</span>
          </div>
          <div className="stat-item">
            <span className="stat-value">{stats.latest_object ?? "-"}</span>
            <span className="stat-label">latest object</span>
          </div>
        </div>
      )}

      {obs.length === 0 ? (
        <div className="empty-state">
          <h3>No observations yet</h3>
          <p>Use the CLI or Search page to add objects.</p>
        </div>
      ) : (
        <div className="card-grid">
          {obs.map((o) => (
            <ObservationCard key={o.id} observation={o} />
          ))}
        </div>
      )}
    </div>
  );
}
