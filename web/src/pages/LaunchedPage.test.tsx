// Launched mode (#258, spec #216; INT-01, LNG-01) at the web's HTTP boundary: the real auth
// provider, the real shell and guards, fetch faked. A learning platform sends the browser to
// /lti/launched with a single-use code in the fragment; the page trades it for a session and opens
// the target page, with no sign-in page and no navigation of our own. A deep-linking launch opens
// the content picker instead (#259, INT-02).
import { StrictMode } from "react";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, matchPath, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import type { Role } from "../auth/types";
import { RequireAuth } from "../components/RequireAuth";
import Shell from "../components/Shell";
import i18n from "../i18n";
import { setLaunch } from "../lti/launch";
import type { LaunchContext, LtiTarget } from "../lti/launch";
import { routes } from "../routes";
import LaunchedPage from "./LaunchedPage";
import LoginPage from "./LoginPage";

vi.mock("../ui/Topo", () => ({ default: () => null })); // a canvas, which jsdom lacks
const frame = vi.hoisted(() => ({ framed: false }));
vi.mock("../lti/frame", () => ({ framed: () => frame.framed }));

const SESSION = "/api/core/v1/lti/session";
const REFRESH = "/api/core/v1/auth/refresh";
const ME = "/api/core/v1/me";
const CATALOG = "/api/core/v1/catalog/courses";
const RESPOND = "/api/core/v1/lti/deep-link-response";
const RETURN_URL = "https://platform.test/deep-link-return";
// A launch never repeats a code, and the page trades each code once: every test gets its own.
let launches = 0;
let CODE = "";
const COURSE = "0b0e7c1e-7c58-4f0c-9c50-2b8f3b1f8a11";
const MODULE = "5d2a9f64-3f3b-4c8e-8a57-6c1d2e9b7f22";
const DRAFT = "9a4c2b7e-1d3f-4e5a-8b6c-7d8e9f0a1b2c";
const DEEP_LINK = "3f2504e0-4f89-41d3-9a0c-0305e82c3301";

interface Call {
  path: string;
  bearer: string | null;
  body: unknown;
}

/** A small core: it trades the code once, issues t1, t2, ..., and records every call. */
const core = {
  calls: [] as Call[],
  issued: 0,
  roles: ["learner"] as Role[],
  launch: {} as LaunchContext,
  refuse: false,
  /** What `POST /v1/lti/deep-link-response` answers: the signed response, or a refusal. */
  deepLink: { status: 200, code: "" },
};

function launchContext(over: Partial<LaunchContext> = {}): LaunchContext {
  return {
    message_type: "LtiResourceLinkRequest",
    target: { target: "dashboard" },
    locale: "lv",
    presentation: "frame",
    group_id: "grp-a1b2c3",
    deep_link: null,
    ...over,
  };
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function issue(extra: object = {}): Response {
  core.issued += 1;
  return json({ access_token: `t${core.issued}`, token_type: "bearer", expires_in: 900, session_expires_in: 28800, ...extra });
}

async function fakeFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const path = String(input);
  const bearer = new Headers(init?.headers).get("Authorization")?.replace(/^Bearer /, "") ?? null;
  const body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
  core.calls.push({ path, bearer, body });
  if (path === SESSION) {
    const used = core.calls.filter((call) => call.path === SESSION).length > 1;
    if (core.refuse || used) return json({ detail: "the launch was refused", code: "lti_code_invalid" }, 401);
    return issue({ launch: core.launch });
  }
  if (path === REFRESH) return bearer ? issue() : json({ detail: "invalid token" }, 401);
  if (path === ME) return json({ sub: "zs-k4m7q2x9", roles: core.roles, clearance: "public" });
  if (path === CATALOG) {
    return json([
      { id: COURSE, title: { lv: "Pirmā palīdzība", en: "First aid" }, status: "published", safety_critical: false, module_count: 1, group_ids: [], updated_at: "2026-12-01T00:00:00Z" },
      { id: DRAFT, title: { lv: "Melnraksts", en: "Draft" }, status: "draft", safety_critical: false, module_count: 0, group_ids: [], updated_at: "2026-12-01T00:00:00Z" },
    ]);
  }
  if (path === `/api/core/v1/courses/${COURSE}`) {
    return json({
      id: COURSE,
      title: { lv: "Pirmā palīdzība", en: "First aid" },
      status: "published",
      safety_critical: false,
      medical_review: "not_performed",
      group_ids: [],
      modules: [{ id: MODULE, course_id: COURSE, position: 1, title: { lv: "Žņaugs", en: "Tourniquet" }, document_id: "d", version_id: "v", page_count: 3, test_id: "t" }],
      final_test_id: "f",
    });
  }
  if (path === RESPOND) {
    if (core.deepLink.status !== 200) return json({ detail: "refused", code: core.deepLink.code }, core.deepLink.status);
    return json({ return_url: RETURN_URL, jwt: "signed.by.core" });
  }
  return json({ detail: "not found" }, 404);
}

const exchanges = () => core.calls.filter((call) => call.path === SESSION);
const stored = () => sessionStorage.getItem("zs.token");

/** Stands in for every page of the app: it says which path opened. */
function Where() {
  const { pathname } = useLocation();
  return <p data-testid="page">{pathname}</p>;
}

async function settle() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
}

/** The app's route tree, with `Where` in place of the pages. */
async function open(entry: string) {
  render(
    <StrictMode>
      <MemoryRouter initialEntries={[entry]}>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/lti/launched" element={<LaunchedPage />} />
            <Route element={<RequireAuth />}>
              <Route element={<Shell />}>
                <Route path="*" element={<Where />} />
              </Route>
            </Route>
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    </StrictMode>,
  );
  await settle();
}

const launched = () => open(`/lti/launched#code=${CODE}`);
const page = () => screen.queryByTestId("page")?.textContent ?? null;

beforeEach(async () => {
  launches += 1;
  CODE = `a-single-use-code-of-enough-length-${launches}`;
  vi.useFakeTimers();
  vi.stubGlobal("fetch", vi.fn(fakeFetch));
  sessionStorage.clear();
  setLaunch(null);
  frame.framed = false;
  Object.assign(core, { calls: [], issued: 0, roles: ["learner"], launch: launchContext(), refuse: false, deepLink: { status: 200, code: "" } });
  await i18n.changeLanguage("lv");
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("a launch opens its target page (INT-01)", () => {
  it("trades the code once, without a bearer token, and stores the session like a sign-in", async () => {
    core.launch = launchContext({ target: { target: "module", module_id: MODULE } });
    await launched();
    expect(exchanges()).toEqual([{ path: SESSION, bearer: null, body: { code: CODE } }]);
    expect(stored()).toBe("t1");
    expect(page()).toBe(`/modules/${MODULE}`);
    expect(core.calls.some((call) => call.path === ME && call.bearer === "t1")).toBe(true);
  });

  const targets: [string, LtiTarget, string][] = [
    ["course", { target: "course", course_id: COURSE }, `/courses/${COURSE}`],
    ["module", { target: "module", module_id: MODULE }, `/modules/${MODULE}`],
    ["module test", { target: "module_test", module_id: MODULE }, `/modules/${MODULE}/test`],
    ["final test", { target: "final_test", course_id: COURSE }, `/courses/${COURSE}/final-test`],
    ["practice of a module", { target: "practice", module_id: MODULE }, `/modules/${MODULE}/practice`],
    ["practice of a course", { target: "practice", course_id: COURSE }, `/courses/${COURSE}/practice`],
    ["assistant", { target: "assistant" }, "/assistant"],
    ["assistant of a course", { target: "assistant", course_id: COURSE }, "/assistant"],
    ["search", { target: "search" }, "/search"],
    ["review queue", { target: "review_queue" }, "/reviews"],
    ["dashboard", { target: "dashboard" }, "/dashboard"],
    ["course administration", { target: "course_admin" }, "/admin/courses"],
    ["administration of one course", { target: "course_admin", course_id: COURSE }, `/admin/courses/${COURSE}`],
  ];

  it.each(targets)("opens the %s page", async (_name, target, path) => {
    core.launch = launchContext({ target });
    await launched();
    expect(page()).toBe(path);
    // The path is a page of the app, not an invention of this test.
    expect(routes.some((route) => matchPath(route.path, path))).toBe(true);
  });

  it("says that practice with no module and no course has no page", async () => {
    core.launch = launchContext({ target: { target: "practice" } as LtiTarget });
    await launched();
    expect(page()).toBeNull();
    expect(screen.getByRole("status").textContent).toContain("Šī lapa vēl nav pieejama");
    expect(stored()).toBe("t1");
  });

  it("removes the code from the address", async () => {
    window.history.replaceState(null, "", `/lti/launched#code=${CODE}`);
    await launched();
    expect(window.location.hash).toBe("");
    window.history.replaceState(null, "", "/");
  });
});

describe("a failed exchange (INT-01)", () => {
  it("tells the person to open the link from the platform again", async () => {
    core.refuse = true;
    await launched();
    expect(screen.getByRole("alert").textContent).toContain("Atveriet saiti no mācību platformas vēlreiz");
    expect(stored()).toBeNull();
    expect(page()).toBeNull();
    expect(screen.queryByLabelText("Lietotājvārds")).toBeNull();
  });

  it("says the same when the address carries no code", async () => {
    await open("/lti/launched");
    expect(screen.getByRole("alert").textContent).toContain("Atveriet saiti no mācību platformas vēlreiz");
    expect(exchanges()).toHaveLength(0);
  });

  it("says the same when core cannot be reached", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))));
    await launched();
    expect(screen.getByRole("alert").textContent).toContain("Atveriet saiti no mācību platformas vēlreiz");
  });
});

describe("launched mode hides our sign-in and navigation (INT-01)", () => {
  it("shows the page without navigation, sign-out, or a language switch", async () => {
    await launched();
    expect(page()).toBe("/dashboard");
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(screen.queryByText("Iziet")).toBeNull();
    expect(screen.queryByRole("group", { name: "Valoda" })).toBeNull();
  });

  it("keeps the navigation for a person who signed in on our own page", async () => {
    sessionStorage.setItem("zs.token", "t0");
    await open("/dashboard");
    expect(page()).toBe("/dashboard");
    expect(screen.getByRole("navigation")).toBeTruthy();
  });

  it("stays in launched mode on a reload, and renews the stored session", async () => {
    await launched();
    cleanup();
    await open("/dashboard");
    expect(page()).toBe("/dashboard");
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(exchanges()).toHaveLength(1);
  });

  it("shows no sign-in page when the session is gone: the person opens the link again", async () => {
    setLaunch(launchContext());
    await open("/dashboard");
    expect(screen.getByRole("alert").textContent).toContain("Atveriet saiti no mācību platformas vēlreiz");
    expect(screen.queryByLabelText("Lietotājvārds")).toBeNull();
    cleanup();
    await open("/login");
    expect(screen.getByRole("alert").textContent).toContain("Atveriet saiti no mācību platformas vēlreiz");
    expect(screen.queryByLabelText("Lietotājvārds")).toBeNull();
  });

  it("renews the session through the refresh route", async () => {
    await launched();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(675_000); // three quarters of 900 s
    });
    expect(core.calls.filter((call) => call.path === REFRESH)).toEqual([{ path: REFRESH, bearer: "t1", body: undefined }]);
    expect(stored()).toBe("t2");
    expect(page()).toBe("/dashboard");
  });
});

describe("the launch locale (LNG-01)", () => {
  it("shows Latvian for a Latvian launch", async () => {
    await i18n.changeLanguage("en");
    core.launch = launchContext({ target: { target: "practice" } });
    await launched();
    expect(i18n.language).toBe("lv");
    expect(screen.getByRole("status").textContent).toContain("Šī lapa vēl nav pieejama");
  });

  it("shows English for an English launch", async () => {
    core.launch = launchContext({ locale: "en", target: { target: "practice" } });
    await launched();
    expect(i18n.language).toBe("en");
    expect(screen.getByRole("status").textContent).toContain("This page is not available yet");
  });
});

describe("a registration that asks for a new tab (INT-01)", () => {
  function message(source: unknown, data: unknown, origin = window.location.origin): MessageEvent {
    const event = new MessageEvent("message", { data, origin });
    Object.defineProperty(event, "source", { value: source });
    return event;
  }

  it("opens the page itself when the platform already opened a tab", async () => {
    core.launch = launchContext({ presentation: "new_tab" });
    await launched();
    expect(page()).toBe("/dashboard");
  });

  it("offers a new tab inside a frame and hands the session to that tab only", async () => {
    frame.framed = true;
    core.launch = launchContext({ presentation: "new_tab" });
    const tab = { postMessage: vi.fn() };
    const opened = vi.fn(() => tab);
    vi.stubGlobal("open", opened);
    await launched();
    expect(page()).toBeNull();
    expect(stored()).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Atvērt jaunā cilnē" }));
    expect(opened).toHaveBeenCalledWith("/lti/launched?handoff=1", "_blank");

    await act(async () => {
      window.dispatchEvent(message({}, { type: "zs-lti-ready" })); // another window: ignored
      window.dispatchEvent(message(tab, { type: "zs-lti-ready" }, "https://elsewhere.test")); // another origin
    });
    expect(tab.postMessage).not.toHaveBeenCalled();

    await act(async () => {
      window.dispatchEvent(message(tab, { type: "zs-lti-ready" }));
    });
    expect(tab.postMessage).toHaveBeenCalledTimes(1);
    const [sent, origin] = tab.postMessage.mock.calls[0];
    expect(origin).toBe(window.location.origin);
    expect(sent.type).toBe("zs-lti-session");
    expect(sent.session.access_token).toBe("t1");
    expect(screen.getByRole("status").textContent).toContain("Lapa ir atvērta jaunā cilnē");
  });

  it("takes the session from the frame that opened the tab", async () => {
    const opener = { postMessage: vi.fn() };
    vi.stubGlobal("opener", opener);
    await open("/lti/launched?handoff=1");
    expect(opener.postMessage).toHaveBeenCalledWith({ type: "zs-lti-ready" }, window.location.origin);
    const session = {
      access_token: "t9",
      token_type: "bearer",
      expires_in: 900,
      launch: launchContext({ presentation: "new_tab", target: { target: "search" } }),
    };
    await act(async () => {
      window.dispatchEvent(message({}, { type: "zs-lti-session", session })); // not the opener: ignored
    });
    expect(stored()).toBeNull();
    await act(async () => {
      window.dispatchEvent(message(opener, { type: "zs-lti-session", session }));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(stored()).toBe("t9");
    expect(page()).toBe("/search");
    expect(exchanges()).toHaveLength(0);
  });

  it("gives up when no frame answers the new tab", async () => {
    vi.stubGlobal("opener", { postMessage: vi.fn() });
    await open("/lti/launched?handoff=1");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(screen.getByRole("alert").textContent).toContain("Atveriet saiti no mācību platformas vēlreiz");
  });
});

describe("a deep-linking launch opens the content picker (INT-02)", () => {
  const submitted = vi.fn();

  async function pick(acceptMultiple: boolean) {
    core.roles = ["instructor"];
    core.launch = launchContext({
      message_type: "LtiDeepLinkingRequest",
      target: null,
      deep_link: { deep_link_id: DEEP_LINK, accept_multiple: acceptMultiple },
    });
    // jsdom does not send forms: record the submit that hands the answer to the platform.
    vi.spyOn(HTMLFormElement.prototype, "submit").mockImplementation(submitted);
    submitted.mockClear();
    await launched();
  }

  const choice = (name: string) => screen.getByLabelText(name) as HTMLInputElement;
  const sent = () => core.calls.filter((call) => call.path === RESPOND);

  async function send() {
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /^Pievienot/ }));
      await vi.advanceTimersByTimeAsync(0);
    });
  }

  it("lists the published courses with their modules and tests, and the tools", async () => {
    await pick(true);
    expect(page()).toBeNull();
    expect(screen.getByRole("heading", { name: "Izvēlieties saturu" })).toBeTruthy();
    expect(screen.getByRole("group", { name: "Pirmā palīdzība" })).toBeTruthy();
    for (const name of ["Pirmā palīdzība", "Žņaugs", "Žņaugs: tests", "Pirmā palīdzība: noslēguma tests"]) {
      expect(choice(name).type).toBe("checkbox");
    }
    for (const name of ["AI palīgs", "Meklēšana", "Pārskatīšanas rinda", "Grupas panelis", "Kursu pārvaldība"]) {
      expect(choice(name)).toBeTruthy();
    }
    // A draft would open nothing for a learner: it is not offered, and core is not asked for it.
    expect(screen.queryByText("Melnraksts")).toBeNull();
    expect(core.calls.some((call) => call.path.endsWith(DRAFT))).toBe(false);
    expect(screen.queryByRole("navigation")).toBeNull();
  });

  it("posts the choice with its titles and hands the signed answer to the platform's return URL", async () => {
    await pick(true);
    expect((screen.getByRole("button", { name: "Pievienot" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(choice("Žņaugs: tests"));
    fireEvent.click(choice("Meklēšana"));
    await send();
    expect(sent()).toEqual([
      {
        path: RESPOND,
        bearer: "t1",
        body: {
          deep_link_id: DEEP_LINK,
          items: [
            { target: { target: "module_test", module_id: MODULE }, title: "Žņaugs: tests" },
            { target: { target: "search" }, title: "Meklēšana" },
          ],
        },
      },
    ]);
    expect(submitted).toHaveBeenCalledTimes(1);
    const form = document.querySelector("form") as HTMLFormElement;
    expect(form.method).toBe("post");
    expect(form.action).toBe(RETURN_URL);
    const field = form.querySelector('input[name="JWT"]') as HTMLInputElement;
    expect(field.type).toBe("hidden");
    expect(field.value).toBe("signed.by.core");
    expect(form.querySelectorAll("input")).toHaveLength(1);
    expect(screen.getByRole("status").textContent).toContain("Izvēle tiek nodota mācību platformai");
  });

  it("offers one choice when the platform takes one item", async () => {
    await pick(false);
    expect(choice("Žņaugs").type).toBe("radio");
    fireEvent.click(choice("Žņaugs"));
    fireEvent.click(choice("Grupas panelis"));
    expect(choice("Žņaugs").checked).toBe(false);
    await send();
    expect((sent()[0].body as { items: unknown[] }).items).toEqual([{ target: { target: "dashboard" }, title: "Grupas panelis" }]);
  });

  it("uses the English titles in an English launch", async () => {
    core.roles = ["instructor"];
    core.launch = launchContext({ locale: "en", message_type: "LtiDeepLinkingRequest", target: null, deep_link: { deep_link_id: DEEP_LINK, accept_multiple: true } });
    await launched();
    expect(choice("Tourniquet: test")).toBeTruthy();
    expect(choice("Review queue")).toBeTruthy();
  });

  it.each([
    [409, "lti_deep_link_used", "Šī izvēle jau ir nodota platformai"],
    [404, "lti_deep_link_unknown", "Satura izvēles laiks ir beidzies"],
    [422, "", "Izvēli neizdevās nodot"],
  ])("says so when core refuses the choice with %i", async (status, code, message) => {
    await pick(true);
    core.deepLink = { status, code };
    fireEvent.click(choice("Meklēšana"));
    await send();
    expect(screen.getByRole("alert").textContent).toContain(message);
    expect(submitted).not.toHaveBeenCalled();
    expect(document.querySelector('input[name="JWT"]')).toBeNull();
  });

  it("shows the picker again on a reload of the landing page", async () => {
    await pick(true);
    cleanup();
    await open("/lti/launched");
    expect(screen.getByRole("heading", { name: "Izvēlieties saturu" })).toBeTruthy();
    expect(exchanges()).toHaveLength(1);
  });
});
