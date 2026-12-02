import { useState } from "react";
import { searchObservations } from "../api";
import ObservationCard from "../components/ObservationCard";

const PAGE_SIZE = 20;

export default function Search() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [searched, setSearched] = useState("");
  const [hasMore, setHasMore] = useState(false);

  async function handleSearch(e) {
    e.preventDefault();
    if (!query.trim() || loading) return;
    const term = query.trim();
    setLoading(true);
    setError("");
    setResults(null);
    try {
      const data = await searchObservations(term, PAGE_SIZE + 1, 0);
      setSearched(term);
      setResults(data.slice(0, PAGE_SIZE));
      setHasMore(data.length > PAGE_SIZE);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function loadMore() {
    if (loading) return;
    setLoading(true);
    setError("");
    try {
      const data = await searchObservations(searched, PAGE_SIZE + 1, results.length);
      setResults((current) => [...current, ...data.slice(0, PAGE_SIZE)]);
      setHasMore(data.length > PAGE_SIZE);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div>
      <h2 className="page-title">Search Objects</h2>

      <form onSubmit={handleSearch} className="search-box">
        <input
          type="text"
          placeholder='e.g. "Apple Pencil"'
          aria-label="Object name"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          autoFocus
        />
        <button type="submit" disabled={loading || !query.trim()}>Search</button>
      </form>

      {loading && results === null && <div className="loading">Searching...</div>}

      {error && <div className="error-message" role="alert">{error}</div>}
      {results === null && !loading && !error && (
        <p className="search-hint">
          Search by all or part of an object name, such as “keys”.
        </p>
      )}

      {results !== null && results.length === 0 && !loading && (
        <div className="no-results">
          No results found. Maybe it's not in memory yet?
        </div>
      )}

      {results && results.length > 0 && (
        <>
        <p className="results-summary" role="status">Showing {results.length} {results.length === 1 ? "result" : "results"} for “{searched}”.</p>
        <div className="card-grid">
          {results.map((o) => (
            <ObservationCard key={o.id} observation={o} />
          ))}
        </div>
        {hasMore && <div className="pagination"><button type="button" className="secondary-button" disabled={loading} onClick={loadMore}>{loading ? "Loading..." : "Load more"}</button></div>}
        </>
      )}
    </div>
  );
}
