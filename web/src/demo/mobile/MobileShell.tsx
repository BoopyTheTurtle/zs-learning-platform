import type { ReactNode } from "react";
import { NavLink, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { useDb } from "../api";
import { Icon } from "../ui";
import HomeScreen from "./HomeScreen";
import OnboardingScreen from "./OnboardingScreen";
import LearnScreen, { LessonScreen, ModuleTestScreen } from "./LearnScreen";
import ScenariosScreen, { ScenarioPlayer } from "./ScenariosScreen";
import HistoryScreen from "./HistoryScreen";
import ProfileScreen from "./ProfileScreen";
import TutorScreen from "./TutorScreen";

const TABS = [
  { to: "/demo/m", label: "Sākums", icon: "home" as const, end: true },
  { to: "/demo/m/macibas", label: "Mācības", icon: "book" as const },
  { to: "/demo/m/scenariji", label: "Scenāriji", icon: "play" as const },
  { to: "/demo/m/ai", label: "AI palīgs", icon: "chat" as const },
];

/** The guardsman's phone app: 390 px wide, one-handed, tab bar at the thumb. */
export default function MobileShell() {
  const { profile } = useDb();
  const { pathname } = useLocation();
  // The tab bar stays visible everywhere except onboarding, so you never lose your way.
  const focus = pathname.startsWith("/demo/m/sakt");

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
      <Route path="macibas" element={<LearnScreen />} />
      <Route path="macibas/modulis/:n" element={<ModuleTestScreen />} />
      <Route path="macibas/:id" element={<LessonScreen />} />
      <Route path="scenariji" element={<ScenariosScreen />} />
      <Route path="scenariji/:id" element={<ScenarioPlayer />} />
      <Route path="ai" element={<TutorScreen />} />
      <Route path="progress" element={<HistoryScreen />} />
      <Route path="profils" element={<ProfileScreen />} />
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
