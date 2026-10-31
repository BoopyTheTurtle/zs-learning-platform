/**
 * Sample data for problem reports, answered inside the browser (VITE_MOCK_REPORTS=1, or
 * `npm run dev:mock`). It stands in for `POST/GET /v1/problem-reports`, the close operation, and
 * `GET /v1/courses/{id}` of contracts/core.openapi.yaml until the web has real courses to report on.
 * Everything else goes to the real services, or to the other mocks. Off by default and never part
 * of a normal build.
 *
 * It holds a few invented reports on one sample course (ids shared with the module-test mock).
 * State lives in memory: a reload forgets new reports and closings. Like the service, it lets
 * learners and instructors file and content owners read and close, and shows no reporter.
 */
import type { ProblemReport, ProblemTargetWire } from "../reports/types";

const COURSE = "b5000000-0000-4000-8000-000000000001";
const MODULES = [
  { id: "b2000000-0000-4000-8000-000000000001", position: 1, title: { lv: "Dežūrdaļas darbs: žurnāls un maiņa", en: "Duty room work: the log and the shift" } },
  { id: "b2000000-0000-4000-8000-000000000002", position: 2, title: { lv: "Dežūrdaļas darbs: ziņojumi", en: "Duty room work: reports" } },
];
const PAGES = 6;

const reports: ProblemReport[] = [
  sample("c0000000-0000-4000-8000-000000000001", { type: "module_page", module_id: MODULES[0].id, page: 3 }, "learner", "Slaidā teikts, ka ierakstu var labot, bet nākamajā slaidā – ka nevar.", 5),
  sample("c0000000-0000-4000-8000-000000000002", { type: "question", question_id: "b1000000-0000-4000-8000-000000000002" }, "learner", "Two answers look correct to me; the question says nothing about the time.", 3),
  sample("c0000000-0000-4000-8000-000000000003", { type: "module_page", module_id: MODULES[1].id, page: 2 }, "instructor", "The picture is cut off on the right.", 1),
];

function sample(id: string, target: ProblemTargetWire, role: "learner" | "instructor", note: string, hoursAgo: number): ProblemReport {
  return {
    id,
    target,
    course_id: COURSE,
    module_id: target.module_id ?? MODULES[0].id,
    question_version: target.type === "question" ? 1 : null,
    status: "open",
    reporter_role: role,
    note,
    created_at: new Date(Date.now() - hoursAgo * 3_600_000).toISOString(),
    closed_by: null,
    closed_at: null,
    owner_note: null,
  };
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function role(init?: RequestInit): string {
  const name = new Headers(init?.headers).get("Authorization")?.replace(/^Bearer /, "") ?? "learner1";
  return ["learner", "instructor", "owner", "admin"].find((r) => name.startsWith(r)) ?? "learner";
}

function route(path: string, query: URLSearchParams, init: RequestInit | undefined): Response | null {
  const who = role(init);
  const method = (init?.method ?? "GET").toUpperCase();
  if (path === "/api/core/v1/problem-reports" && method === "POST") {
    if (who !== "learner" && who !== "instructor") return json({ detail: "role not permitted" }, 403);
    const body = JSON.parse(String(init?.body ?? "{}")) as { target: ProblemTargetWire; note: string };
    const target = body.target;
    const module = MODULES.find((m) => m.id === target.module_id);
    if (target.type === "module_page" && !module) return json({ detail: "not found" }, 404);
    if (target.type === "module_page" && (target.page ?? 0) > PAGES) return json({ detail: "page is outside the module" }, 422);
    const report = sample(crypto.randomUUID(), target, who as "learner" | "instructor", body.note, 0);
    report.module_id = module?.id ?? MODULES[0].id;
    reports.push(report);
    return json(report, 201);
  }
  if (path === "/api/core/v1/problem-reports" && method === "GET") {
    if (who !== "owner") return json({ detail: "role not permitted" }, 403);
    const status = query.get("status") ?? "open";
    return json(reports.filter((r) => r.status === status));
  }
  const close = path.match(/^\/api\/core\/v1\/problem-reports\/([^/]+)\/close$/);
  if (close && method === "POST") {
    if (who !== "owner") return json({ detail: "role not permitted" }, 403);
    const report = reports.find((r) => r.id === close[1]);
    if (!report) return json({ detail: "not found" }, 404);
    if (report.status === "closed") return json({ detail: "this report is already closed", code: "already_closed" }, 409);
    const body = JSON.parse(String(init?.body ?? "{}")) as { owner_note: string };
    Object.assign(report, { status: "closed", owner_note: body.owner_note, closed_by: "mock-owner", closed_at: new Date().toISOString() });
    return json(report);
  }
  if (path === `/api/core/v1/courses/${COURSE}` && method === "GET") {
    return json({
      id: COURSE,
      title: { lv: "Dežūrdaļas darbs (paraugs)", en: "Duty room work (sample)" },
      safety_critical: false,
      status: "published",
      group_ids: [],
      modules: MODULES.map((m) => ({ ...m, course_id: COURSE, document_id: "d1000000-0000-4000-8000-000000000001", version_id: "a1000000-0000-4000-8000-000000000001", page_count: PAGES, test_id: m.id })),
      final_test_id: null,
    });
  }
  return null;
}

export function installReportsMock(): void {
  const real = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const parsed = new URL(url, window.location.origin);
    const response = route(parsed.pathname, parsed.searchParams, init);
    if (!response) return real(input, init);
    await new Promise((resolve) => setTimeout(resolve, 200));
    return response;
  };
  console.info("[mock] sample problem reports are on: filing, the owner's queue, and closing are answered in the browser");
}
