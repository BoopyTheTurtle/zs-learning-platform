import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, useLocation } from "react-router-dom";
import { request } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import DeepLinkPicker from "../lti/DeepLinkPicker";
import { framed } from "../lti/frame";
import { setLaunch, targetPath, useLaunch } from "../lti/launch";
import type { LtiSession } from "../lti/launch";

type Phase = "working" | "failed" | "open" | "offer_tab" | "in_tab";

const READY = "zs-lti-ready";
const SESSION = "zs-lti-session";
const HANDOFF_WAIT_MS = 10_000;

// The code works once, and React may run an effect twice: one exchange per code, shared.
const exchanges = new Map<string, Promise<LtiSession>>();

function exchange(code: string): Promise<LtiSession> {
  let pending = exchanges.get(code);
  if (!pending) {
    pending = request<LtiSession>("/v1/lti/session", { method: "POST", body: JSON.stringify({ code }) });
    exchanges.set(code, pending);
  }
  return pending;
}

function isSession(value: unknown): value is LtiSession {
  const session = value as LtiSession | null;
  return !!session && typeof session.access_token === "string" && typeof session.launch === "object";
}

/**
 * Where a platform's launch lands (#258): `/lti/launched#code=...`. The page trades the code for
 * a session at core, keeps it the way a sign-in is kept, and opens the launch's target page.
 * It shows no sign-in form: when the exchange fails, the person opens the link from the platform
 * again.
 */
export default function LaunchedPage() {
  const { t, i18n } = useTranslation();
  const { status, adopt } = useAuth();
  const location = useLocation();
  const launch = useLaunch();
  const [phase, setPhase] = useState<Phase>("working");
  const held = useRef<LtiSession | null>(null);
  const code = new URLSearchParams(location.hash.replace(/^#/, "")).get("code");
  const handoff = new URLSearchParams(location.search).has("handoff");

  useEffect(() => {
    let live = true;
    /** Keep the session, enter launched mode, and follow the launch's language. */
    const enter = async (session: LtiSession) => {
      setLaunch(session.launch);
      await i18n.changeLanguage(session.launch.locale === "en" ? "en" : "lv");
      await adopt(session);
      if (live) setPhase("open");
    };

    if (code) {
      // The code leaves the address bar and the history at once.
      if (window.location.hash) window.history.replaceState(window.history.state, "", window.location.pathname);
      exchange(code)
        .then(async (session) => {
          if (!live) return;
          if (session.launch.presentation === "new_tab" && framed()) {
            held.current = session;
            await i18n.changeLanguage(session.launch.locale === "en" ? "en" : "lv");
            if (live) setPhase("offer_tab");
          } else await enter(session);
        })
        .catch(() => live && setPhase("failed"));
      return () => {
        live = false;
      };
    }

    if (handoff && window.opener) {
      // A new tab that the framed app opened: the frame holds the session and hands it over.
      const opener = window.opener as Window;
      const receive = (event: MessageEvent) => {
        if (event.origin !== window.location.origin || event.source !== opener) return;
        const data = event.data as { type?: string; session?: unknown } | null;
        if (data?.type !== SESSION || !isSession(data.session)) return;
        window.clearTimeout(giveUp);
        window.removeEventListener("message", receive);
        void enter(data.session);
      };
      const giveUp = window.setTimeout(() => live && setPhase("failed"), HANDOFF_WAIT_MS);
      window.addEventListener("message", receive);
      opener.postMessage({ type: READY }, window.location.origin);
      return () => {
        live = false;
        window.clearTimeout(giveUp);
        window.removeEventListener("message", receive);
      };
    }

    // No code: a reload of this page. A stored launch opens its page again; anything else fails.
    setPhase(launch ? "open" : "failed");
    return () => {
      live = false;
    };
    // The stored launch changes as a result of this effect, so it is no dependency of it.
  }, [code, handoff, adopt, i18n]);

  /** Open the app in a new tab and give that tab the session when it asks. */
  function openTab() {
    const session = held.current;
    const tab = window.open("/lti/launched?handoff=1", "_blank");
    if (!session || !tab) return;
    const answer = (event: MessageEvent) => {
      if (event.origin !== window.location.origin || event.source !== tab) return;
      if ((event.data as { type?: string } | null)?.type !== READY) return;
      window.removeEventListener("message", answer);
      tab.postMessage({ type: SESSION, session }, window.location.origin);
      held.current = null;
      setPhase("in_tab");
    };
    window.addEventListener("message", answer);
  }

  if (phase === "failed" || (phase === "open" && status === "anonymous")) {
    return (
      <main className="launched-note">
        <p role="alert">{t("lti.reopen")}</p>
      </main>
    );
  }
  if (phase === "offer_tab") {
    return (
      <main className="launched-note">
        <p>{t("lti.newTabNote")}</p>
        <button type="button" className="btn" onClick={openTab}>
          {t("lti.openTab")}
        </button>
      </main>
    );
  }
  if (phase === "in_tab") {
    return (
      <main className="launched-note">
        <p role="status">{t("lti.openedInTab")}</p>
      </main>
    );
  }
  if (phase === "open" && status === "authenticated" && launch) {
    const path = targetPath(launch);
    if (path) return <Navigate to={path} replace />;
    // A deep-linking request names no page: the instructor picks one (#259).
    if (!launch.target && launch.deep_link) return <DeepLinkPicker deepLink={launch.deep_link} />;
    return (
      <main className="launched-note">
        <p role="status">{t("lti.noPage")}</p>
      </main>
    );
  }
  return <p className="muted">{t("common.loading")}</p>;
}
