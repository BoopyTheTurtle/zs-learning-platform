import type { ReactNode } from "react";
import { NavLink, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { useDb } from "../api";
import { Icon } from "../ui";
import HomeScreen from "./HomeScreen";
import LibraryScreen from "./LibraryScreen";
import OnboardingScreen from "./OnboardingScreen";
import ProgressScreen from "./ProgressScreen";
import ScenarioScreen from "./ScenarioScreen";
import TutorScreen from "./TutorScreen";
import WeakTopicsScreen from "./WeakTopicsScreen";

const TABS = [
  { to: "/demo/m", label: "Sākums", icon: "home" as const, end: true },
  { to: "/demo/m/trenins", label: "Treniņš", icon: "play" as const },
  { to: "/demo/m/ai", label: "AI instruktors", icon: "chat" as const },
  { to: "/demo/m/progress", label: "Progress", icon: "chart" as const },
  { to: "/demo/m/biblioteka", label: "Rokasgrāmata", icon: "book" as const },
];

/** The guardsman's phone app: 390 px wide, one-handed, tab bar at the thumb. */
export default function MobileShell() {
  const { profile } = useDb();
  const { pathname } = useLocation();
  const focus = pathname.startsWith("/demo/m/sakt") || pathname.startsWith("/demo/m/trenins");

  return (
    <div className="phone-stage">
      <div className="phone">
        <Routes>
          <Route path="sakt" element={<OnboardingScreen />} />
          <Route path="*" element={profile ? <AppRoutes /> : <Navigate to="/demo/m/sakt" replace />} />
        </Routes>
        {!focus && profile && (
          <nav className="tabbar" aria-label="Lietotnes navigācija">
            {TABS.map((t) => (
              <NavLink key={t.to} to={t.to} end={t.end}>
                <Icon name={t.icon} size={22} />
                {t.label}
              </NavLink>
            ))}
          </nav>
        )}
      </div>
    </div>
  );
}

function AppRoutes() {
  return (
    <Routes>
      <Route index element={<HomeScreen />} />
      <Route path="trenins" element={<ScenarioScreen />} />
      <Route path="ai" element={<TutorScreen />} />
      <Route path="temas" element={<WeakTopicsScreen />} />
      <Route path="progress" element={<ProgressScreen />} />
      <Route path="biblioteka" element={<LibraryScreen />} />
      <Route path="*" element={<Navigate to="/demo/m" replace />} />
    </Routes>
  );
}

/** Top bar for inner screens: back button, title, optional action. */
export function AppBar({ title, back, action }: { title: string; back?: string | true; action?: ReactNode }) {
  const navigate = useNavigate();
  return (
    <header className="app-bar">
      {back && (
        <button type="button" className="icon-btn" aria-label="Atpakaļ" onClick={() => (back === true ? navigate(-1) : navigate(back))}>
          <Icon name="back" />
        </button>
      )}
      <h1 className="grow">{title}</h1>
      {action}
    </header>
  );
}
