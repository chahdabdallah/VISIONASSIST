import { NavLink, Outlet } from "react-router-dom"; // Import navigation links and the active page outlet.
import "./App.css"; // Import the dashboard layout styles.
import { useDashboardSession } from "./DashboardSessionContext";
import { useNavigate } from "react-router-dom";

export default function App() { // Define the shared dashboard layout.
  const { sessionId, clearSession } = useDashboardSession();
  const navigate = useNavigate();
  return ( // Return the interface displayed on every page.
    <div className="dashboard"> {/* Wrap the complete application. */}
      <header className="dashboard-header"> {/* Display the application header. */}
        <a className="brand" href="/">VISIONASSIST</a> {/* Link the brand to Overview. */}
        <div className="header-session-controls">
          <span className="connection-badge">{sessionId ? `Session ${sessionId.slice(0, 8)}` : "Not connected"}</span>
          {sessionId && <button type="button" onClick={() => { clearSession(); navigate("/"); }} aria-label="Forget dashboard session and clear protected cached data">Forget session</button>}
        </div>
      </header>

      <nav className="dashboard-nav" aria-label="Main navigation"> {/* Provide accessible navigation. */}
        <NavLink to="/" end>Overview</NavLink> {/* Link to the Overview page. */}
        <NavLink to="/live">Live Stream</NavLink> {/* Link to the Live Stream page. */}
        <NavLink to="/frames">Frame Timeline</NavLink> {/* Link to the frames page. */}
        <NavLink to="/questions">Q&amp;A History</NavLink> {/* Link to the questions page. */}
      </nav>

      <main className="dashboard-main" id="main-content"> {/* Provide the main content area. */}
        <Outlet /> {/* Display whichever page matches the current route. */}
      </main>

      <footer className="dashboard-footer"> {/* Display a simple application footer. */}
        VISIONASSIST — Dashboard foundation
      </footer>
    </div>
  );
}
