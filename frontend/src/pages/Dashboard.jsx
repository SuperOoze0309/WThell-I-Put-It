import { useEffect, useRef, useState } from "react";
import { fetchObservations, fetchStats } from "../api";
import ObservationCard from "../components/ObservationCard";
import { Link } from "react-router-dom";

const PAGE_SIZE = 30;

export default function Dashboard() {
  const [obs, setObs] = useState([]);
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadingStats, setLoadingStats] = useState(true);
  const [recordError, setRecordError] = useState("");
  const [statsError, setStatsError] = useState("");
  const [loadingMore, setLoadingMore] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const mounted = useRef(false);
  const recordsRequest = useRef(0);
  const statsRequest = useRef(0);

  async function loadRecords() {
    const request = ++recordsRequest.current;
    setLoading(true);
    setRecordError("");
    try {
      const data = await fetchObservations(PAGE_SIZE + 1, 0);
      if (mounted.current && recordsRequest.current === request) {
        setObs(data.slice(0, PAGE_SIZE));
        setHasMore(data.length > PAGE_SIZE);
      }
    } catch (err) {
      if (mounted.current && recordsRequest.current === request) setRecordError(err.message);
    } finally {
      if (mounted.current && recordsRequest.current === request) setLoading(false);
    }
  }

  async function loadStats() {
    const request = ++statsRequest.current;
    setLoadingStats(true);
    setStatsError("");
    try {
      const data = await fetchStats();
      if (mounted.current && statsRequest.current === request) setStats(data);
    } catch (err) {
      if (mounted.current && statsRequest.current === request) setStatsError(err.message);
    } finally {
      if (mounted.current && statsRequest.current === request) setLoadingStats(false);
    }
  }

  useEffect(() => {
    mounted.current = true;
    loadRecords();
    loadStats();
    return () => {
      mounted.current = false;
      recordsRequest.current++;
      statsRequest.current++;
    };
  }, []);

  async function loadMore() {
    if (loadingMore) return;
    const request = ++recordsRequest.current;
    setLoadingMore(true);
    setRecordError("");
    try {
      const data = await fetchObservations(PAGE_SIZE + 1, obs.length);
      if (mounted.current && recordsRequest.current === request) {
        setObs((current) => [...current, ...data.slice(0, PAGE_SIZE)]);
        setHasMore(data.length > PAGE_SIZE);
      }
    } catch (err) {
      if (mounted.current && recordsRequest.current === request) setRecordError(err.message);
    } finally {
      if (mounted.current && recordsRequest.current === request) setLoadingMore(false);
    }
  }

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
      {loadingStats && !stats && <p className="field-hint" role="status">Loading statistics...</p>}
      {statsError && <div className="error-message" role="alert">Statistics unavailable: {statsError} <button type="button" className="secondary-button" onClick={loadStats} disabled={loadingStats}>Retry statistics</button></div>}

      {loading ? <div className="loading">Loading observations...</div> : recordError && obs.length === 0 ? (
        <div className="error-message" role="alert">Could not load observations: {recordError} <button type="button" className="secondary-button" onClick={loadRecords}>Retry observations</button></div>
      ) : obs.length === 0 ? (
        <div className="empty-state">
          <h3>No observations yet</h3>
          <p><Link to="/add">Add an observation</Link> to start remembering where things are.</p>
        </div>
      ) : (
        <div className="card-grid">
          {obs.map((o) => <ObservationCard key={o.id} observation={o} />)}
        </div>
      )}
      {recordError && obs.length > 0 && <div className="error-message" role="alert">Could not load more observations: {recordError}</div>}
      {!loading && hasMore && obs.length > 0 && (
        <div className="pagination">
          <button type="button" className="secondary-button" disabled={loadingMore} onClick={loadMore}>{loadingMore ? "Loading..." : recordError ? "Retry loading more" : "Load more"}</button>
          <span>Showing {obs.length} observations</span>
        </div>
      )}
    </div>
  );
}
