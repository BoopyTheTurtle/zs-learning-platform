import { useTranslation } from "react-i18next";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { routes, visibleTo } from "../routes";
import { displayCode } from "../ui/code";
import Icon from "../ui/Icon";
import Topo from "../ui/Topo";
import LanguageSwitch from "./LanguageSwitch";
import ThemeToggle from "./ThemeToggle";

/** Instructor, content owner, and administrator: left navigation and a wide content area. */
export default function DeskShell() {
  const { t } = useTranslation();
  const { user, logout } = useAuth();
  const { pathname } = useLocation();
  const roles = user?.roles ?? [];
  const items = routes.filter((route) => route.desk && visibleTo(route, roles));
  const current = items.find((route) => pathname === route.path || pathname.startsWith(`${route.path}/`));
  const role = roles[0];
  const roleLabel = role ? t(`roles.${role}`) : "";

  return (
    <div className="desk">
      <aside className="desk-side">
        <div className="stack" style={{ gap: "0.2rem" }}>
          <span className="eyebrow">{t("app.title")}</span>
          <strong>{roleLabel}</strong>
        </div>
        <nav aria-label={t("nav.label")}>
          {items.map((route) => (
            <NavLink key={route.path} to={route.path}>
              <Icon name={route.icon} size={18} />
              {t(route.labelKey)}
            </NavLink>
          ))}
        </nav>
        <div className="side-foot">
          <span className="eyebrow">{user ? displayCode(user.sub) : ""}</span>
          <div className="tools">
            <LanguageSwitch />
            <ThemeToggle />
          </div>
          <button type="button" className="btn btn-secondary btn-sm" onClick={logout}>
            {t("auth.logout")}
          </button>
        </div>
      </aside>
      <main className="desk-main">
        <div className="crumbs">
          <span>{t("app.title")}</span>/<span>{roleLabel}</span>/<b>{current ? t(current.labelKey) : ""}</b>
        </div>
        <Topo seed={9} label={roleLabel.toUpperCase()} />
        <Outlet />
      </main>
    </div>
  );
}
