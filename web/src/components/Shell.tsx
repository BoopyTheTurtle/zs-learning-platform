import { useTranslation } from "react-i18next";
import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { routes, visibleTo } from "../routes";
import LanguageSwitch from "./LanguageSwitch";

/** Header, role-aware navigation, and the page outlet. Mobile first: the nav wraps. */
export default function Shell() {
  const { t } = useTranslation();
  const { user, logout } = useAuth();
  const items = routes.filter((route) => route.nav !== false && visibleTo(route, user?.roles ?? []));

  return (
    <div className="shell">
      <header className="shell-header">
        <strong className="brand">{t("app.title")}</strong>
        <div className="shell-tools">
          <LanguageSwitch />
          <button type="button" onClick={logout}>
            {t("auth.logout")}
          </button>
        </div>
      </header>
      <nav className="shell-nav" aria-label={t("nav.label")}>
        {items.map((route) => (
          <NavLink key={route.path} to={route.path} end={route.path === "/"}>
            {t(route.labelKey)}
          </NavLink>
        ))}
      </nav>
      <main className="shell-main">
        <Outlet />
      </main>
    </div>
  );
}
