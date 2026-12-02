import { NavLink } from "react-router-dom";

export default function Navbar() {
  return (
    <nav className="sidebar">
      <h1>Where？？？</h1>
      <NavLink to="/" end className={({ isActive }) => isActive ? "active" : ""}>
        Dashboard
      </NavLink>
      <NavLink to="/search" className={({ isActive }) => isActive ? "active" : ""}>
        Search
      </NavLink>
      <NavLink to="/add" className={({ isActive }) => isActive ? "active" : ""}>
        Add observation
      </NavLink>
      <NavLink to="/settings" className={({ isActive }) => isActive ? "active" : ""}>
        Settings
      </NavLink>
    </nav>
  );
}
