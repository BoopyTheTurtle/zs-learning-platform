import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, useLocation } from "react-router-dom";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import { DEMO_GROUPS, DEMO_PASSWORD, DEMO_PROFILES_ENABLED } from "../auth/demoProfiles";
import LanguageSwitch from "../components/LanguageSwitch";
import { useLaunch } from "../lti/launch";
import { landing } from "../routes";
import ThemeToggle from "../components/ThemeToggle";
import Icon from "../ui/Icon";
import { ArrowBox, SimBadge } from "../ui/marks";
import Topo from "../ui/Topo";

export default function LoginPage() {
  const { t } = useTranslation();
  const { status, user, sessionEnded, login } = useAuth();
  const from = (useLocation().state as { from?: unknown } | null)?.from;
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const passwordInput = useRef<HTMLInputElement>(null);
  const launch = useLaunch();

  // Back to the page the person was on, when the role that signed in may open it; otherwise home.
  if (status === "authenticated") return <Navigate to={landing(from, user?.roles ?? [])} replace />;
  // Launched mode shows no sign-in form (#258): the person opens the link from the platform again.
  if (launch) return <p role="alert">{t("lti.reopen")}</p>;

  async function signIn(name: string, secret: string) {
    setBusy(true);
    setError(null);
    try {
      await login(name, secret);
    } catch (e) {
      setError(e instanceof ApiError && e.status === 401 ? t("auth.badCredentials") : t("errors.generic"));
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void signIn(username, password);
  }

  /** A demo profile signs in at once when the developer set the password, else it fills in the handle. */
  function pick(name: string) {
    setUsername(name);
    if (DEMO_PASSWORD) void signIn(name, DEMO_PASSWORD);
    else passwordInput.current?.focus();
  }

  return (
    <main className="login">
      <Topo seed={5} label={t("app.title").toUpperCase()} />
      <div className="login-body">
        <div className="login-tools">
          <span className="eyebrow">{t("app.subtitle")}</span>
          <div className="tools">
            <LanguageSwitch />
            <ThemeToggle />
          </div>
        </div>
        <h1>{t("app.title")}</h1>
        <form onSubmit={submit}>
          <h2>{t("auth.loginTitle")}</h2>
          {sessionEnded && (
            <p role="status" className="notice">
              {t("auth.sessionEnded")}
            </p>
          )}
          <label>
            {t("auth.username")}
            <input
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoComplete="username"
              autoCapitalize="none"
              required
            />
          </label>
          <label>
            {t("auth.password")}
            <input
              ref={passwordInput}
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
              required
            />
          </label>
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
            <span>{t("auth.submit")}</span>
            <ArrowBox />
          </button>
        </form>

        {DEMO_PROFILES_ENABLED && (
          <section className="profiles" aria-labelledby="demo-profiles-title">
            <div className="row-between wrap">
              <h2 id="demo-profiles-title">{t("demo.title")}</h2>
              <span className="badge badge-warn">{t("demo.devOnly")}</span>
            </div>
            <p className="small muted">{DEMO_PASSWORD ? t("demo.introSignIn") : t("demo.introFill")}</p>
            {DEMO_GROUPS.map((group) => (
              <div key={group.role} className="profile-group">
                <span className="section-title">{t(`roles.${group.role}`)}</span>
                <div className="profile-list">
                  {group.profiles.map((profile) => (
                    <button key={profile.username} type="button" disabled={busy} onClick={() => pick(profile.username)}>
                      <span className="mono">{profile.username}</span>
                      <span className="grow small muted">{t(profile.noteKey)}</span>
                      <Icon name="arrow" size={16} />
                    </button>
                  ))}
                </div>
              </div>
            ))}
            <div className="profile-group">
              <span className="section-title">{t("demo.commander")}</span>
              <div className="profile-list">
                <button type="button" disabled>
                  <span className="grow small muted">{t("demo.commanderNote")}</span>
                  <SimBadge />
                </button>
              </div>
            </div>
          </section>
        )}
      </div>
    </main>
  );
}
