import { Component, lazy, Suspense } from "react";
import { Routes, Route, useLocation } from "react-router-dom";
import Navbar from "./components/Navbar";
import Dashboard from "./pages/Dashboard";

const Search = lazy(() => import("./pages/Search"));
const ObservationDetail = lazy(() => import("./pages/ObservationDetail"));
const Settings = lazy(() => import("./pages/Settings"));
const AddObservation = lazy(() => import("./pages/AddObservation"));

class RouteBoundary extends Component {
  state = { failed: false };

  static getDerivedStateFromError() { return { failed: true }; }

  render() {
    if (this.state.failed) {
      return (
        <div className="error-message" role="alert">
          Could not load this page. <button className="secondary-button" type="button" onClick={() => window.location.reload()}>Reload page</button>
        </div>
      );
    }
    return this.props.children;
  }
}

export default function App() {
  const location = useLocation();
  return (
    <div className="app-layout">
      <Navbar />
      <main className="main-content">
        <RouteBoundary key={location.pathname}>
          <Suspense fallback={<div className="loading" role="status">Loading page...</div>}>
            <Routes>
              <Route path="/" element={<Dashboard />} />
              <Route path="/search" element={<Search />} />
              <Route path="/add" element={<AddObservation />} />
              <Route path="/observation/:id" element={<ObservationDetail />} />
              <Route path="/settings" element={<Settings />} />
            </Routes>
          </Suspense>
        </RouteBoundary>
      </main>
    </div>
  );
}
