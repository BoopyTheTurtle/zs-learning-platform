import { useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import AdminPage from "./desk/AdminPage";
import CommanderPage from "./desk/CommanderPage";
import InstructorPage from "./desk/InstructorPage";
import PilotPage from "./desk/PilotPage";
import MobileShell from "./mobile/MobileShell";
import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import "./demo.css";

/**
 * The clickable TCCC/CLS prototype under /demo. It runs on simulated services (api.ts) and
 * needs no sign-in, so it works with the backend down. Real screens replace it page by page.
 */
type Theme = "dark" | "light";

function readTheme(): Theme {
  try {
    return localStorage.getItem("zs.demo.theme") === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
}

export default function DemoApp() {
  const [theme, setTheme] = useState<Theme>(readTheme);
  useEffect(() => {
    try {
      localStorage.setItem("zs.demo.theme", theme);
    } catch {
      // Storage blocked: the choice lasts for this page view.
    }
    document.body.dataset.zsTheme = theme;
    // Canvas strips read their colours once; tell them to redraw.
    requestAnimationFrame(() => window.dispatchEvent(new Event("zs-theme")));
  }, [theme]);
  return (
    <div className="zs" lang="lv" data-theme={theme}>
      <DemoStrip theme={theme} onTheme={() => setTheme(theme === "dark" ? "light" : "dark")} />
      <Routes>
        <Route index element={<Navigate to="/demo/m" replace />} />
        <Route path="m/*" element={<MobileShell />} />
        <Route path="instruktors" element={<InstructorPage />} />
        <Route path="komandieris" element={<CommanderPage />} />
        <Route path="pilots" element={<PilotPage />} />
        <Route path="admin" element={<AdminPage />} />
        <Route path="*" element={<Navigate to="/demo" replace />} />
      </Routes>
    </div>
  );
}

function DemoStrip({ theme, onTheme }: { theme: Theme; onTheme: () => void }) {
  return (
    <div className="demo-strip" role="note">
      <strong style={{ whiteSpace: "nowrap" }}>PROTOTIPS</strong>
      <nav aria-label="Demonstrācijas lomas">
        <NavLink to="/demo/m">Zemessargs</NavLink>
        <NavLink to="/demo/instruktors">Instruktors</NavLink>
        <NavLink to="/demo/komandieris">Komandieris</NavLink>
        <NavLink to="/demo/pilots">Rādītāji</NavLink>
        <NavLink to="/demo/admin">Administrators</NavLink>
      </nav>
      <button type="button" className="theme-btn" onClick={onTheme} aria-label={theme === "dark" ? "Ieslēgt gaišo režīmu" : "Ieslēgt tumšo režīmu"}>
        {theme === "dark" ? "Gaišs" : "Tumšs"}
      </button>
    </div>
  );
}
