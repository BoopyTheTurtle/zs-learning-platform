import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import type { Role } from "../auth/types";
import { useLaunch } from "../lti/launch";

/** Layout route: sends anonymous visitors to the login page, which returns them to the page they were on. */
export function RequireAuth() {
  const { status } = useAuth();
  const location = useLocation();
  const { t } = useTranslation();
  const launch = useLaunch();
  if (status === "loading") return <p className="muted">{t("common.loading")}</p>;
  // Launched mode has no sign-in page of ours (#258): the platform signs the person in.
  if (status === "anonymous" && launch) return <p role="alert">{t("lti.reopen")}</p>;
  if (status === "anonymous") return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <Outlet />;
}

/**
 * Hides a page the role has no business seeing. This is a courtesy: the server checks every
 * request on its own (SEC-19), so a user who edits the client still gets nothing.
 */
export function RequireRole({ roles, children }: { roles: Role[] | "any"; children: ReactNode }) {
  const { hasRole } = useAuth();
  const { t } = useTranslation();
  if (roles !== "any" && !hasRole(...roles)) return <p role="alert">{t("errors.forbidden")}</p>;
  return <>{children}</>;
}
