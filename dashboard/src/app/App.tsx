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
        <a className="brand" href="/" aria-label="VISIONASSIST control room, go to Overview"> {/* Link the brand to Overview. */}
          <svg className="brand-mark" width="36" height="36" viewBox="0 0 30 30" aria-hidden="true" fill="none" stroke="url(#va-mark)" strokeWidth="2.4" strokeLinecap="round">
            <defs><linearGradient id="va-mark" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#A24DFF" /><stop offset="1" stopColor="#5ED4FF" /></linearGradient></defs>
            <path d="M4 15a11 11 0 0 1 22 0" /><path d="M9 15a6 6 0 0 1 12 0" /><circle cx="15" cy="15" r="2.2" fill="#8E80FF" stroke="none" /><path d="M4 15a11 11 0 0 0 22 0" strokeOpacity=".35" />
          </svg>
          <span className="brand-name">VISIONASSIST<span className="brand-sub">CONTROL ROOM</span></span>
        </a>
        <div className="header-session-controls">
          <span className={sessionId ? "connection-badge connection-badge-live" : "connection-badge"}>{sessionId ? `Session ${sessionId.slice(0, 8)}` : "Not connected"}</span>
          {sessionId && <button type="button" onClick={() => { clearSession(); navigate("/"); }} aria-label="Forget dashboard session and clear protected cached data">Forget session</button>}
        </div>
      </header>

      <nav className="dashboard-nav" aria-label="Main navigation"> {/* Provide accessible navigation. */}
        <NavLink to="/" end>Overview</NavLink> {/* Link to the Overview page. */}
        <NavLink to="/live">Live Stream</NavLink> {/* Link to the Live Stream page. */}
        <NavLink to="/frames">Frame Timeline</NavLink> {/* Link to the frames page. */}
        <NavLink to="/questions">Q&amp;A History</NavLink> {/* Link to the questions page. */}
        <NavLink to="/summary">Trip Summary</NavLink> {/* Link to the trip summary page. */}
      </nav>

      <main className="dashboard-main" id="main-content"> {/* Provide the main content area. */}
        <Outlet /> {/* Display whichever page matches the current route. */}
      </main>

      <footer className="dashboard-footer"> {/* Privacy promises shown on every page. */}
        <span>No face recognition</span>
        <span>Faces blurred before frames are saved</span>
        <span>Answers say when they are not sure</span>
      </footer>
    </div>
  );
}
