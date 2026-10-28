import { useTranslation } from "react-i18next";
import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { routes } from "../routes";
import { displayCode } from "../ui/code";
import Icon from "../ui/Icon";
import LanguageSwitch from "./LanguageSwitch";
import ThemeToggle from "./ThemeToggle";

/**
 * The learner's phone layout (390 px first): the code, the tools, the page, and four tabs that
 * stay visible everywhere. A learner shows as a code such as ZS-Q2X9, never as a name.
 */
export default function LearnerShell() {
  const { t } = useTranslation();
  const { user, logout } = useAuth();
  const tabs = routes.filter((route) => route.tab);
  return (
    <div className="learner">
      <header className="topbar">
        <span className="code" aria-label={t("shell.codeLabel")}>
          {user ? displayCode(user.sub) : ""}
        </span>
        <div className="tools">
          <LanguageSwitch />
          <ThemeToggle />
          <button type="button" className="tool-btn" onClick={logout}>
            {t("auth.logout")}
          </button>
        </div>
      </header>
      <main className="learner-main">
        <Outlet />
      </main>
      <nav className="tabbar" aria-label={t("nav.label")}>
        {tabs.map((route) => (
          <NavLink key={route.path} to={route.path} end={route.path === "/"}>
            <Icon name={route.icon} />
            {t(route.labelKey)}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
