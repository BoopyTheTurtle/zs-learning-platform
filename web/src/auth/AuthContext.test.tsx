// Session renewal and session end (#187, #188, spec #173; SEC-03) at the web's HTTP boundary: the
// real auth provider with a small child, fetch faked, and time driven by fake timers. The tests
// assert what a person sees and which calls leave the browser. Core's own renewal tests cover the
// maximum session length.
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import {
  MemoryRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
} from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RequireAuth, RequireRole } from "../components/RequireAuth";
import Shell from "../components/Shell";
import i18n from "../i18n";
import { installKnowledgeMock } from "../mock/knowledge";
import LoginPage from "../pages/LoginPage";
import { routes } from "../routes";
import { AuthProvider, useAuth } from "./AuthContext";
import type { Role } from "./types";

vi.mock("../ui/Topo", () => ({ default: () => null })); // a canvas, which jsdom lacks

const TOKEN_KEY = "zs.token";
const REFRESH = "/api/core/v1/auth/refresh";
const ME = "/api/core/v1/me";
const COURSES = "/api/core/v1/courses";

interface Call {
  path: string;
  bearer: string | null;
}

/** A small core: it issues t1, t2, ... and records every call that leaves the browser. */
const core = {
  calls: [] as Call[],
  issued: 0,
  expiresIn: 900,
  roles: ["instructor"] as Role[],
  /** Answers for the next renewals, first in first out; none queued means success. */
  renewals: [] as ("ok" | "down" | "offline" | "refused")[],
  /** When set, a renewal waits here until the test lets it go. */
  hold: null as Promise<void> | null,
  /** The maximum session length in seconds, counted from sign-in; null means core reports none. */
  sessionMax: null as number | null,
  sessionEnd: null as number | null,
  /** When true, core refuses every other call with a 401. */
  dead: false,
  /** Tokens that core answers 401 `token_stale` on the courses call (#251). */
  stale: [] as string[],
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function issue(): Response {
  core.issued += 1;
  const token = {
    access_token: `t${core.issued}`,
    token_type: "bearer",
    expires_in: core.expiresIn,
  };
  if (core.sessionEnd === null) return json(token);
  // As core does: a token never outlives the session, and the response says how long the session has left.
  const left = Math.round((core.sessionEnd - Date.now()) / 1000);
  return json({
    ...token,
    expires_in: Math.min(core.expiresIn, left),
    session_expires_in: left,
  });
}

async function fakeFetch(
  input: RequestInfo | URL,
  init?: RequestInit,
): Promise<Response> {
  const path = String(input);
  const bearer =
    new Headers(init?.headers).get("Authorization")?.replace(/^Bearer /, "") ??
    null;
  core.calls.push({ path, bearer });
  if (path === "/api/core/v1/auth/login") {
    core.sessionEnd =
      core.sessionMax === null ? null : Date.now() + core.sessionMax * 1000;
    return issue();
  }
  if (path === REFRESH) {
    if (core.hold) await core.hold;
    const answer = core.renewals.shift() ?? "ok";
    if (answer === "offline") throw new TypeError("Failed to fetch");
    if (answer === "down") return json({ detail: "unavailable" }, 503);
    if (answer === "refused" || !bearer)
      return json({ detail: "invalid token" }, 401);
    if (core.sessionEnd !== null && Date.now() >= core.sessionEnd)
      return json({ detail: "session ended" }, 401);
    return issue();
  }
  if (path === COURSES && bearer && core.stale.includes(bearer)) {
    return json(
      { detail: "Token predates an access change", code: "token_stale" },
      401,
    );
  }
  if (path === COURSES)
    return core.dead ? json({ detail: "invalid token" }, 401) : json([]);
  if (path === ME)
    return json({
      sub: "zs-user-ab12",
      roles: core.roles,
      clearance: "internal",
    });
  return json({ detail: "not found" }, 404);
}

const renewals = () => core.calls.filter((call) => call.path === REFRESH);
const stored = () => sessionStorage.getItem(TOKEN_KEY);

function Probe() {
  const { status, user, login, logout } = useAuth();
  return (
    <div>
      <p data-testid="status">{status}</p>
      <p data-testid="roles">{user?.roles.join(",") ?? ""}</p>
      <button type="button" onClick={() => void login("instructor1", "secret")}>
        sign in
      </button>
      <button type="button" onClick={logout}>
        sign out
      </button>
    </div>
  );
}

const status = () => screen.getByTestId("status").textContent;

/** Let time pass, with every timer and every answer that falls due on the way. */
async function pass(seconds: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(seconds * 1000);
  });
}

async function start() {
  render(
    <AuthProvider>
      <Probe />
    </AuthProvider>,
  );
  await pass(0);
}

async function signIn() {
  await start();
  fireEvent.click(screen.getByText("sign in"));
  await pass(0);
  expect(status()).toBe("authenticated");
}

function show(visibility: "visible" | "hidden") {
  vi.spyOn(document, "visibilityState", "get").mockReturnValue(visibility);
  document.dispatchEvent(new Event("visibilitychange"));
}

beforeEach(async () => {
  vi.useFakeTimers();
  vi.stubGlobal("fetch", vi.fn(fakeFetch));
  sessionStorage.clear();
  Object.assign(core, {
    calls: [],
    issued: 0,
    expiresIn: 900,
    roles: ["instructor"],
    renewals: [],
    hold: null,
    stale: [],
  });
  Object.assign(core, { sessionMax: null, sessionEnd: null, dead: false });
  await i18n.changeLanguage("lv");
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("session renewal (SEC-03)", () => {
  it("renews before the token expires and replaces the stored token", async () => {
    await signIn();
    expect(stored()).toBe("t1");

    await pass(674);
    expect(renewals()).toHaveLength(0);

    await pass(1); // three quarters of 900 s
    expect(renewals()).toEqual([{ path: REFRESH, bearer: "t1" }]);
    expect(stored()).toBe("t2");

    await pass(225); // the first token's expiry passes
    expect(status()).toBe("authenticated");
  });

  it("schedules the next renewal from the new response", async () => {
    await signIn();
    core.expiresIn = 400;
    await pass(675);
    expect(renewals()).toHaveLength(1);

    await pass(299);
    expect(renewals()).toHaveLength(1);
    await pass(1); // three quarters of the new 400 s
    expect(renewals()).toHaveLength(2);
    expect(renewals()[1].bearer).toBe("t2");
    expect(stored()).toBe("t3");
  });

  it("renews at once on start with a stored token, and keeps renewing", async () => {
    sessionStorage.setItem(TOKEN_KEY, "kept");
    await start();

    expect(renewals()).toEqual([{ path: REFRESH, bearer: "kept" }]);
    expect(stored()).toBe("t1");
    expect(status()).toBe("authenticated");
    expect(
      core.calls.filter((call) => call.path === ME).map((call) => call.bearer),
    ).toEqual(["t1"]);

    await pass(675);
    expect(renewals()).toHaveLength(2);
  });

  it("signs out on start when core refuses the stored token", async () => {
    sessionStorage.setItem(TOKEN_KEY, "dead");
    core.renewals = ["refused"];
    await start();

    expect(status()).toBe("anonymous");
    expect(stored()).toBeNull();
    await pass(60);
    expect(renewals()).toHaveLength(1);
  });

  it.each(["down", "offline"] as const)(
    "retries one failed renewal while the token lives (core %s)",
    async (failure) => {
      await signIn();
      core.renewals = [failure];
      await pass(675);
      expect(renewals()).toHaveLength(1);
      expect(stored()).toBe("t1");

      await pass(10);
      expect(renewals()).toHaveLength(2);
      expect(stored()).toBe("t2");

      await pass(225); // the first token's expiry passes
      expect(status()).toBe("authenticated");
    },
  );

  it("retries a failed renewal once only, and the session ends when the token expires", async () => {
    await signIn();
    core.renewals = ["down", "down"];
    await pass(675 + 10);
    expect(renewals()).toHaveLength(2);

    await pass(214);
    expect(renewals()).toHaveLength(2);
    expect(status()).toBe("authenticated");

    await pass(1); // 900 s: the token is dead
    expect(status()).toBe("anonymous");
    expect(stored()).toBeNull();
  });

  it("renews at once when the tab becomes visible past its schedule", async () => {
    await signIn();
    show("hidden");
    // The laptop sleeps: the clock moves on and no timer fires.
    vi.setSystemTime(Date.now() + 700_000);
    expect(renewals()).toHaveLength(0);

    show("visible");
    await pass(0);
    expect(renewals()).toEqual([{ path: REFRESH, bearer: "t1" }]);
    expect(stored()).toBe("t2");
  });

  it("leaves the schedule alone when the tab becomes visible before it", async () => {
    await signIn();
    await pass(300);
    show("hidden");
    show("visible");
    await pass(0);
    expect(renewals()).toHaveLength(0);

    await pass(375);
    expect(renewals()).toHaveLength(1);
  });

  it("stops renewing after sign-out", async () => {
    await signIn();
    fireEvent.click(screen.getByText("sign out"));
    expect(status()).toBe("anonymous");

    await pass(3600);
    show("visible");
    await pass(0);
    expect(renewals()).toHaveLength(0);
    expect(stored()).toBeNull();
  });

  it("drops a renewal that answers after sign-out", async () => {
    await signIn();
    let release = () => {};
    core.hold = new Promise<void>((resolve) => {
      release = resolve;
    });
    await pass(675);
    expect(renewals()).toHaveLength(1);

    fireEvent.click(screen.getByText("sign out"));
    release();
    await pass(3600);

    expect(status()).toBe("anonymous");
    expect(stored()).toBeNull();
    expect(renewals()).toHaveLength(1);
  });

  it("SEC-03: a role changed since sign-in reaches the navigation at the next renewal", async () => {
    render(
      <MemoryRouter>
        <AuthProvider>
          <Routes>
            <Route element={<Shell />}>
              <Route path="*" element={<Probe />} />
            </Route>
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );
    await pass(0);
    fireEvent.click(screen.getByText("sign in"));
    await pass(0);
    expect(screen.getByRole("link", { name: "Grupas panelis" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Jautājumu rinda" })).toBeNull();

    core.roles = ["content_owner"];
    await pass(675);

    expect(screen.getByTestId("roles").textContent).toBe("content_owner");
    expect(screen.getByRole("link", { name: "Jautājumu rinda" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Grupas panelis" })).toBeNull();
  });
});

const NOTICE_LV = "Sesija ir beigusies. Piesakieties vēlreiz, lai turpinātu.";
const NOTICE_EN = "Your session has ended. Sign in again to continue.";

/** A page of the app: it shows where the person is and makes one call to core on request. */
function Page() {
  const { get } = useAuth();
  const location = useLocation();
  return (
    <div>
      <p data-testid="page">{location.pathname + location.search}</p>
      <Probe />
      <button
        type="button"
        onClick={() => void get("/v1/courses").catch(() => {})}
      >
        load
      </button>
    </div>
  );
}

/** The app's own routes, roles, guards, and sign-in page, with the small page above in every place. */
async function open(entry: string | { pathname: string; state: unknown }) {
  render(
    <MemoryRouter initialEntries={[entry]}>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<RequireAuth />}>
            {routes.map((route) => (
              <Route
                key={route.path}
                path={route.path}
                element={
                  <RequireRole roles={route.roles}>
                    <Page />
                  </RequireRole>
                }
              />
            ))}
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
  await pass(0);
}

const page = () => screen.queryByTestId("page")?.textContent ?? null;
const onSignInPage = () =>
  screen.queryByRole("heading", { name: "Pieteikšanās" }) !== null;
const notice = () => screen.queryByRole("status")?.textContent ?? null;

async function typeSignIn(username: string) {
  fireEvent.change(screen.getByLabelText("Lietotājvārds"), {
    target: { value: username },
  });
  fireEvent.change(screen.getByLabelText("Parole"), {
    target: { value: "secret" },
  });
  fireEvent.submit(screen.getByLabelText("Parole").closest("form")!);
  await pass(0);
}

/** Open the app at a path while signed out, and sign in on the sign-in page it shows. */
async function signInAt(path: string, username = "instructor1") {
  await open(path);
  expect(onSignInPage()).toBe(true);
  await typeSignIn(username);
  expect(page()).toBe(path);
}

describe("session end (SEC-03)", () => {
  it("SEC-03: a 401 on renewal ends the session and shows the notice on the sign-in page", async () => {
    await signInAt("/dashboard");
    core.renewals = ["refused"];
    await pass(675);

    expect(onSignInPage()).toBe(true);
    expect(notice()).toBe(NOTICE_LV);
    expect(stored()).toBeNull();
  });

  it("SEC-03: a 401 on any call ends the session and shows the notice", async () => {
    await signInAt("/dashboard");
    core.dead = true;
    fireEvent.click(screen.getByText("load"));
    await pass(0);

    expect(onSignInPage()).toBe(true);
    expect(notice()).toBe(NOTICE_LV);
    expect(stored()).toBeNull();
  });

  it("SEC-03: a stale token is refreshed once and the call retried, without signing out", async () => {
    await signInAt("/dashboard");
    core.stale = ["t1"];
    fireEvent.click(screen.getByText("load"));
    await pass(0);

    expect(onSignInPage()).toBe(false);
    expect(stored()).toBe("t2");
    expect(
      core.calls.filter((c) => c.path === COURSES).map((c) => c.bearer),
    ).toEqual(["t1", "t2"]);
    expect(renewals()).toHaveLength(1);
  });

  it("SEC-03: calls that go stale together share one refresh", async () => {
    await signInAt("/dashboard");
    core.stale = ["t1"];
    core.hold = new Promise<void>((resolve) => setTimeout(resolve, 100));
    fireEvent.click(screen.getByText("load"));
    fireEvent.click(screen.getByText("load"));
    await pass(1);

    expect(renewals()).toHaveLength(1);
    expect(
      core.calls.filter((c) => c.path === COURSES).map((c) => c.bearer),
    ).toEqual(["t1", "t1", "t2", "t2"]);
    expect(onSignInPage()).toBe(false);
  });

  it("SEC-03: a second stale answer ends the session", async () => {
    await signInAt("/dashboard");
    core.stale = ["t1", "t2"];
    fireEvent.click(screen.getByText("load"));
    await pass(0);

    expect(renewals()).toHaveLength(1);
    expect(onSignInPage()).toBe(true);
    expect(notice()).toBe(NOTICE_LV);
    expect(stored()).toBeNull();
  });

  it("SEC-03: a refused refresh after a stale answer ends the session", async () => {
    await signInAt("/dashboard");
    core.stale = ["t1"];
    core.renewals = ["refused"];
    fireEvent.click(screen.getByText("load"));
    await pass(0);

    expect(onSignInPage()).toBe(true);
    expect(stored()).toBeNull();
  });

  it("shows the notice when the token expires after two failed renewals", async () => {
    await signInAt("/dashboard");
    core.renewals = ["down", "down"];
    await pass(900);

    expect(onSignInPage()).toBe(true);
    expect(notice()).toBe(NOTICE_LV);
  });

  it("shows the notice on start when core refuses the stored token, and returns to the page", async () => {
    sessionStorage.setItem(TOKEN_KEY, "dead");
    core.renewals = ["refused"];
    await open("/dashboard");

    expect(onSignInPage()).toBe(true);
    expect(notice()).toBe(NOTICE_LV);

    await typeSignIn("instructor1");
    expect(page()).toBe("/dashboard");
  });

  it("SEC-03: the session ends at the maximum length core reports, with the notice and no failed call", async () => {
    core.sessionMax = 1000;
    await signInAt("/dashboard");

    await pass(675); // the renewed token lives 325 s, to the end of the session
    expect(renewals()).toHaveLength(1);
    expect(stored()).toBe("t2");

    await pass(324);
    expect(page()).toBe("/dashboard");

    await pass(1); // 1000 s: the maximum session length
    expect(onSignInPage()).toBe(true);
    expect(notice()).toBe(NOTICE_LV);
    expect(stored()).toBeNull();
    // No renewal could extend the session, so none left the browser and core refused nothing.
    expect(renewals()).toHaveLength(1);
  });

  it("ends the session without a call when the tab shows again after the maximum length", async () => {
    core.sessionMax = 1000;
    await signInAt("/dashboard");
    await pass(675);
    show("hidden");
    // The laptop sleeps past the end of the session: the clock moves on and no timer fires.
    vi.setSystemTime(Date.now() + 400_000);

    show("visible");
    await pass(0);
    expect(onSignInPage()).toBe(true);
    expect(notice()).toBe(NOTICE_LV);
    expect(renewals()).toHaveLength(1);
  });

  it("a learner whose test was open returns to the test after signing in again", async () => {
    core.roles = ["learner"];
    await signInAt("/modules/tccc-1/test", "learner1");
    core.renewals = ["refused"];
    await pass(675);
    expect(notice()).toBe(NOTICE_LV);

    await typeSignIn("learner1");
    expect(page()).toBe("/modules/tccc-1/test");
    expect(notice()).toBeNull();
  });

  it("returns to the page with its query after signing in again", async () => {
    await signInAt("/search?q=turnikets");
    core.dead = true;
    fireEvent.click(screen.getByText("load"));
    await pass(0);
    expect(onSignInPage()).toBe(true);

    core.dead = false;
    await typeSignIn("instructor1");
    expect(page()).toBe("/search?q=turnikets");
  });

  it("SEC-03: sign-in as a role that may not open the recorded page opens home", async () => {
    await signInAt("/dashboard");
    core.renewals = ["refused"];
    await pass(675);
    expect(onSignInPage()).toBe(true);

    core.roles = ["learner"];
    await typeSignIn("learner1");
    expect(page()).toBe("/");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it.each(["//evil.example/dashboard", "https://evil.example/", "/nowhere"])(
    "opens home when the recorded path is no page of this app (%s)",
    async (from) => {
      await open({ pathname: "/login", state: { from } });
      await typeSignIn("instructor1");
      expect(page()).toBe("/");
    },
  );

  it("a plain sign-out shows no notice", async () => {
    await signInAt("/dashboard");
    fireEvent.click(screen.getByText("sign out"));
    await pass(0);

    expect(onSignInPage()).toBe(true);
    expect(notice()).toBeNull();
  });

  it("a sign-out after an ended session and a new sign-in shows no notice", async () => {
    await signInAt("/dashboard");
    core.renewals = ["refused"];
    await pass(675);
    await typeSignIn("instructor1");

    fireEvent.click(screen.getByText("sign out"));
    await pass(0);
    expect(onSignInPage()).toBe(true);
    expect(notice()).toBeNull();
  });

  it("the notice follows the language: Latvian first, English second", async () => {
    await signInAt("/dashboard");
    core.renewals = ["refused"];
    await pass(675);
    expect(notice()).toBe(NOTICE_LV);

    await act(async () => {
      await i18n.changeLanguage("en");
    });
    expect(notice()).toBe(NOTICE_EN);
  });
});

describe("mock mode (SEC-03)", () => {
  it("serves the renewal route, so a mock session renews like a real one", async () => {
    vi.spyOn(console, "info").mockImplementation(() => {});
    installKnowledgeMock(); // wraps the fake core above; the mock must answer before it
    sessionStorage.setItem(TOKEN_KEY, "owner1");
    await start();
    await pass(1);

    expect(status()).toBe("authenticated");
    expect(screen.getByTestId("roles").textContent).toBe("content_owner");
    expect(stored()).toBe("owner1");
    expect(core.calls).toEqual([]);
  });

  it("answers a renewal with a token response, and refuses one without a token, as core does", async () => {
    vi.spyOn(console, "info").mockImplementation(() => {});
    installKnowledgeMock();
    const renewed = fetch(REFRESH, {
      method: "POST",
      headers: { Authorization: "Bearer owner1" },
    });
    const refused = fetch(REFRESH, { method: "POST" });
    await pass(1);
    expect((await renewed).status).toBe(200);
    expect(await (await renewed).json()).toEqual({
      access_token: "owner1",
      expires_in: 3600,
    });
    expect((await refused).status).toBe(401);
    expect(core.calls).toEqual([]);
  });
});
