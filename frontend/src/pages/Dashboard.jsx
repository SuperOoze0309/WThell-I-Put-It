import { useEffect, useState } from "react";
import { fetchObservations, fetchStats } from "../api";
import ObservationCard from "../components/ObservationCard";
import { Link } from "react-router-dom";

const PAGE_SIZE = 30;

export default function Dashboard() {
  const [obs, setObs] = useState([]);
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [loadingMore, setLoadingMore] = useState(false);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    Promise.all([fetchObservations(PAGE_SIZE, 0), fetchStats()])
      .then(([observations, s]) => {
        if (!active) return;
        setObs(observations);
        setStats(s);
      })
      .catch((err) => { if (active) setError(err.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  async function loadMore() {
    if (loadingMore) return;
    setLoadingMore(true);
    setError("");
    try {
      const more = await fetchObservations(PAGE_SIZE, obs.length);
      setObs((current) => [...current, ...more]);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingMore(false);
    }
  }

  if (loading) return <div className="loading">Loading...</div>;
  if (error && !stats) return <div className="error-message" role="alert">{error}</div>;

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
          <p><Link to="/add">Add an observation</Link> to start remembering where things are.</p>
        </div>
      ) : (
        <div className="card-grid">
          {obs.map((o) => (
            <ObservationCard key={o.id} observation={o} />
          ))}
        </div>
      )}
      {error && <div className="error-message" role="alert">{error}</div>}
      {stats && obs.length < stats.total && (
        <div className="pagination">
          <button type="button" className="secondary-button" disabled={loadingMore} onClick={loadMore}>{loadingMore ? "Loading..." : "Load more"}</button>
          <span>Showing {obs.length} of {stats.total}</span>
        </div>
      )}
    </div>
  );
}
