/**
 * Sample course data for the course pages, answered inside the browser (VITE_MOCK_CORE=1, or
 * `npm run dev:mock`). It stands in for `GET /v1/catalog/courses`, `/v1/courses/{id}`,
 * `/v1/modules/{id}`, `PUT /v1/modules/{id}/viewed-slides/{page}`, `/v1/courses/{id}/progress`,
 * the module test operations (coreTest.ts), and the group dashboard and recommendations
 * (coreDashboard.ts) of contracts/core.openapi.yaml. Everything else goes on to the next layer. Off by default and
 * never part of a normal build. Install it before the knowledge mock so that one answers the
 * sign-in and the slide images for the same sample documents.
 *
 * The course is invented: three modules over public sample documents, with module 3 missing, so the
 * missing-module note shows. Viewed slides last for the browser session (sessionStorage).
 *
 * The course has a final test. `learner1` meets it locked and can unlock it only as far as the
 * sample allows (module 2 ends with a free-text answer that nobody grades here). `learner2` starts
 * with every module complete, so the open, passed, and exhausted states can be walked.
 */
import { dashboardRoute } from "./coreDashboard";
import { bestScore, FINAL_TEST_ID, finalProgress, testRoute } from "./coreTest";
import { DOCS } from "./knowledge";

export const COURSE_ID = "c0000000-0000-4000-8000-000000000001";
const PASS_MARK = 80;

/** Positions 1, 2, and 4: the course lacks module 3. */
export const MODULES = [
  { n: 1, doc: DOCS[0], title: { lv: "Dežūrdaļas darba kārtība", en: "Duty desk procedure" } },
  { n: 2, doc: DOCS[3], title: { lv: "Sardzes dienesta pamati", en: "Guard duty basics" } },
  { n: 4, doc: DOCS[4], title: { lv: "Orientēšanās vietā", en: "Orientation on the ground" } },
].map((m) => ({
  id: `a0000000-0000-4000-8000-00000000000${m.n}`,
  course_id: COURSE_ID,
  position: m.n,
  title: m.title,
  document_id: m.doc.id,
  version_id: m.doc.version,
  page_count: m.doc.pages.length,
  test_id: `e0000000-0000-4000-8000-00000000000${m.n}`,
}));

type SampleModule = (typeof MODULES)[number];

const TITLE = { lv: "Paraugkurss: dežūra un sardze", en: "Sample course: duty and guard service" };
const STORE_KEY = "zs.mock.viewed";

type Viewed = Record<string, number[]>;

function load(): Viewed {
  try {
    return JSON.parse(sessionStorage.getItem(STORE_KEY) ?? "{}") as Viewed;
  } catch {
    return {};
  }
}

function save(viewed: Viewed): void {
  try {
    sessionStorage.setItem(STORE_KEY, JSON.stringify(viewed));
  } catch {
    // Storage blocked: the mock forgets on reload.
  }
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function notFound(): Response {
  return json({ detail: "not found" }, 404);
}

/**
 * Module 1 starts with its test already passed, so the list shows every state next to the others.
 * A test taken in the browser (coreTest.ts) sets the score of its module.
 */
function moduleProgress(module: SampleModule, viewed: Viewed, allDone = false) {
  const seen = allDone ? Array.from({ length: module.page_count }, (_, i) => i + 1) : viewed[module.id] ?? [];
  const taken = bestScore.get(module.id) ?? (module.position === 1 || allDone ? 90 : null);
  const passed = taken !== null && taken >= PASS_MARK;
  const score = taken;
  return {
    module_id: module.id,
    position: module.position,
    title: module.title,
    status: passed && seen.length === module.page_count ? "completed" : seen.length > 0 || passed ? "in_progress" : "not_started",
    slides_viewed: seen.length,
    slide_count: module.page_count,
    slides_complete: seen.length === module.page_count,
    test: {
      test_id: module.test_id,
      pass_mark_percent: PASS_MARK,
      attempts: passed ? 1 : 0,
      best_score_percent: score,
      last_score_percent: score,
      passed,
      awaiting_review: false,
    },
    completed_at: passed && seen.length === module.page_count ? "2026-10-29T09:00:00Z" : null,
  };
}

function route(path: string, lang: "lv" | "en", init: RequestInit | undefined): Response | null {
  const method = (init?.method ?? "GET").toUpperCase();
  // The sample token is the sign-in name. `learner2` has finished every module.
  const learner = new Headers(init?.headers).get("Authorization")?.replace(/^Bearer /, "") ?? "learner1";
  const allDone = learner.startsWith("learner2");
  const base = "/api/core";
  if (!path.startsWith(`${base}/v1/`)) return null;
  const rest = path.slice(base.length);
  const viewed = load();

  if (method === "GET" && rest === "/v1/catalog/courses") {
    return json([
      {
        id: COURSE_ID,
        title: TITLE,
        safety_critical: false,
        status: "published",
        module_count: MODULES.length,
        group_ids: ["g-1"],
        updated_at: "2026-10-29T08:00:00Z",
      },
    ]);
  }
  if (method === "GET" && rest === `/v1/courses/${COURSE_ID}`) {
    return json({
      id: COURSE_ID,
      title: TITLE,
      description: {
        lv: "Paraugs rādīšanai: trīs moduļi par dežūru, sardzi un orientēšanos.",
        en: "Sample for the demo: three modules on duty, guard service, and orientation.",
      },
      safety_critical: false,
      medical_review: "not_performed",
      status: "published",
      group_ids: ["g-1"],
      modules: MODULES,
      final_test_id: FINAL_TEST_ID,
    });
  }
  if (method === "GET" && rest === `/v1/courses/${COURSE_ID}/progress`) {
    const modules = MODULES.map((m) => moduleProgress(m, viewed, allDone));
    const final = finalProgress(learner, modules.every((m) => m.status === "completed"));
    return json({
      course_id: COURSE_ID,
      learner_id: "mock-learner",
      modules,
      final_test: final,
      modules_completed: modules.filter((m) => m.status === "completed").length,
      modules_total: modules.length,
      rule_complete: final.state === "passed",
    });
  }
  const unlocked = MODULES.every((m) => moduleProgress(m, viewed, allDone).status === "completed");
  const tested = testRoute(rest, method, lang, init, MODULES, { learner, unlocked });
  if (tested) return tested;
  const board = dashboardRoute(rest, method, lang, { id: COURSE_ID, title: TITLE, modules: MODULES });
  if (board) return board;
  const found = rest.match(/^\/v1\/modules\/([^/]+)(?:\/viewed-slides\/(\d+))?$/);
  if (found) {
    const module = MODULES.find((m) => m.id === found[1]);
    if (!module) return notFound();
    if (method === "GET" && found[2] === undefined) return json(module);
    if (method === "PUT" && found[2] !== undefined) {
      const page = Number(found[2]);
      if (page < 1 || page > module.page_count) return json({ detail: "page out of range" }, 422);
      viewed[module.id] = [...new Set([...(viewed[module.id] ?? []), page])];
      save(viewed);
      return json(moduleProgress(module, viewed, allDone));
    }
  }
  return null;
}

export function installCoreMock(): void {
  const real = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const { pathname, searchParams } = new URL(url, window.location.origin);
    const response = route(pathname, searchParams.get("lang") === "en" ? "en" : "lv", init);
    if (!response) return real(input, init);
    await new Promise((resolve) => setTimeout(resolve, 200));
    return response;
  };
  console.info("[mock] sample course data is on: catalog, course, module, progress, module tests, the group dashboard, and recommendations are answered in the browser");
}
