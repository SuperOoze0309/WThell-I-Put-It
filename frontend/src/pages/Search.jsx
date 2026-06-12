import { useState } from "react";
import { searchObservations } from "../api";
import ObservationCard from "../components/ObservationCard";

export default function Search() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);

  async function handleSearch(e) {
    e.preventDefault();
    if (!query.trim()) return;
    setLoading(true);
    try {
      const data = await searchObservations(query.trim());
      setResults(data);
    } catch (err) {
      console.error(err);
      setResults([]);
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
          placeholder='e.g. "Where is my Apple Pencil?"'
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          autoFocus
        />
        <button type="submit">Search</button>
      </form>

      {loading && <div className="loading">Searching...</div>}

      {results === null && !loading && (
        <p className="search-hint">
          Type an object name and press Enter or click Search.
        </p>
      )}

      {results !== null && results.length === 0 && !loading && (
        <div className="no-results">
          No results found. Maybe it's not in memory yet?
        </div>
      )}

      {results && results.length > 0 && (
        <div className="card-grid">
          {results.map((o) => (
            <ObservationCard key={o.id} observation={o} />
          ))}
        </div>
      )}
    </div>
  );
}
