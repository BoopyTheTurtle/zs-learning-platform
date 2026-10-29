/**
 * Sample data for the course admin pages, answered inside the browser (VITE_MOCK_CORE=1, or
 * `npm run dev:mock`). It stands in, for staff only, for `GET /v1/catalog/courses`, `/v1/courses/{id}`,
 * `PATCH /v1/courses/{id}`, `POST /v1/courses/{id}/unpublish`, `GET /v1/groups`,
 * `GET /v1/modules/{id}/questions`, `POST /v1/proposals` of kind `course_publication` and its approval, and
 * `POST /v1/modules/{id}/question-drafts` of contracts/core.openapi.yaml. Learners fall through to
 * the course mock. Install it last, after core.ts and questions.ts: it reads the questions mock, so
 * approving a draft in the owner's queue lets this course publish.
 *
 * Two draft courses: the sample course with its first two modules, and an empty one that shows the
 * "no modules" reason. The mock enforces core's publication rule (every module needs an approved
 * question) and the roles: an instructor asks and assigns groups, the content owner approves and
 * unpublishes. It never drafts questions: the real endpoint needs a model, so the mock answers 503
 * and the page shows that, not an invented result. State lives in memory; a reload resets it. The
 * mock writes no audit event.
 */
import { COURSE_ID, MODULES } from "./core";
import { questionsOfModule } from "./questions";

const EMPTY_ID = "c0000000-0000-4000-8000-000000000002";
const GROUPS = [
  { id: "g-1", label: "Grupa Alfa", member_role: "instructor" },
  { id: "g-2", label: "Grupa Bravo", member_role: "instructor" },
];

interface MockCourse {
  id: string;
  title: { lv: string; en: string };
  status: "draft" | "published";
  group_ids: string[];
  modules: typeof MODULES;
  published_at: string | null;
}

const courses: MockCourse[] = [
  {
    id: COURSE_ID,
    title: { lv: "Paraugkurss: dežūra un sardze", en: "Sample course: duty and guard service" },
    status: "draft",
    group_ids: [],
    modules: MODULES.slice(0, 2),
    published_at: null,
  },
  {
    id: EMPTY_ID,
    title: { lv: "Tukšs kurss", en: "Empty course" },
    status: "draft",
    group_ids: [],
    modules: [],
    published_at: null,
  },
];

interface MockRequest {
  id: string;
  course_id: string;
  status: "draft" | "approved";
  proposed_by: string;
  created_at: string;
}
const requests: MockRequest[] = [];

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function who(init?: RequestInit): string {
  const name = new Headers(init?.headers).get("Authorization")?.replace(/^Bearer /, "") ?? "learner1";
  return ["learner", "instructor", "owner", "admin"].find((r) => name.startsWith(r)) ?? "learner";
}

function detail(course: MockCourse) {
  return {
    id: course.id,
    title: course.title,
    description: null,
    safety_critical: false,
    medical_review: "not_performed",
    status: course.status,
    group_ids: course.group_ids,
    modules: course.modules,
    final_test_id: null,
    created_by: "mock-instructor",
    created_at: "2026-10-29T08:00:00Z",
    updated_at: new Date().toISOString(),
    published_at: course.published_at,
    published_by: course.published_at ? "mock-owner" : null,
  };
}

function summary(course: MockCourse) {
  return {
    id: course.id,
    title: course.title,
    safety_critical: false,
    status: course.status,
    module_count: course.modules.length,
    group_ids: course.group_ids,
    updated_at: new Date().toISOString(),
  };
}

/** Core's rule: at least one module, and an approved question in every one (CNT-02). */
function blocker(course: MockCourse): string | null {
  if (course.modules.length === 0) return "the course has no modules";
  const bare = course.modules.some((m) => !questionsOfModule(m.id).some((q) => q.status === "approved"));
  return bare ? "every module needs an approved question" : null;
}

function proposalView(request: MockRequest) {
  return {
    id: request.id,
    kind: "course_publication",
    status: request.status,
    origin: "human",
    proposed_by: request.proposed_by,
    target_id: request.course_id,
    course_id: request.course_id,
    module_id: null,
    created_at: request.created_at,
    decided_by: null,
    decided_at: null,
    decision_note: null,
  };
}

function route(path: string, query: URLSearchParams, init: RequestInit | undefined): Response | null {
  const base = "/api/core/v1";
  if (!path.startsWith(`${base}/`)) return null;
  const rest = path.slice(base.length);
  const method = (init?.method ?? "GET").toUpperCase();
  const role = who(init);
  const staff = role === "owner" || role === "instructor";
  if (!staff) return null; // learners and administrators meet the course mock

  if (rest === "/catalog/courses" && method === "GET") return json(courses.map(summary));
  if (rest === "/groups" && method === "GET") return json(role === "instructor" ? GROUPS : []);

  const one = rest.match(/^\/courses\/([^/]+)(\/unpublish)?$/);
  if (one) {
    const course = courses.find((c) => c.id === one[1]);
    if (!course) return null;
    if (!one[2] && method === "GET") return json(detail(course));
    if (!one[2] && method === "PATCH") {
      if (role !== "instructor") return json({ detail: "role not permitted" }, 403);
      const ids = (JSON.parse(String(init?.body ?? "{}")) as { group_ids?: string[] }).group_ids ?? course.group_ids;
      if (ids.some((id) => !GROUPS.some((g) => g.id === id))) return json({ detail: "unknown group, or one you do not instruct" }, 422);
      course.group_ids = [...new Set(ids)].sort();
      return json(detail(course));
    }
    if (one[2] && method === "POST") {
      if (role !== "owner") return json({ detail: "role not permitted" }, 403);
      if (course.status !== "published") return json({ detail: "the course is already a draft", code: "not_published" }, 409);
      Object.assign(course, { status: "draft", published_at: null });
      return json(detail(course));
    }
  }

  const questions = rest.match(/^\/modules\/([^/]+)\/questions$/);
  if (questions && method === "GET") {
    const status = query.get("status");
    return json(questionsOfModule(questions[1]).filter((q) => !status || q.status === status));
  }

  if (/^\/modules\/[^/]+\/question-drafts$/.test(rest) && method === "POST") {
    // Drafting needs a model. The mock has none and invents nothing.
    return json({ detail: "the sample data has no model behind it, so no questions are drafted", code: "ai_unavailable" }, 503);
  }

  if (rest === "/proposals" && method === "GET" && query.get("kind") === "course_publication") {
    const wanted = query.get("status") ?? "draft";
    return json(
      requests
        .filter((r) => r.status === wanted && (!query.get("course_id") || r.course_id === query.get("course_id")))
        .map(proposalView),
    );
  }
  if (rest === "/proposals" && method === "POST") {
    const body = JSON.parse(String(init?.body ?? "{}")) as { kind?: string; course_id?: string };
    if (body.kind !== "course_publication") return null;
    const course = courses.find((c) => c.id === body.course_id);
    if (!course) return json({ detail: "not found" }, 404);
    if (course.status === "published") return json({ detail: "the course is already published", code: "course_published" }, 409);
    const wrong = blocker(course);
    if (wrong) return json({ detail: wrong }, 422);
    if (requests.some((r) => r.course_id === course.id && r.status === "draft")) {
      return json({ detail: "the course already waits for a decision", code: "already_proposed" }, 409);
    }
    const request: MockRequest = {
      id: `f3000000-0000-4000-8000-${String(requests.length + 1).padStart(12, "0")}`,
      course_id: course.id,
      status: "draft",
      proposed_by: `mock-${role}`,
      created_at: new Date().toISOString(),
    };
    requests.push(request);
    return json(proposalView(request), 201);
  }

  const approve = rest.match(/^\/proposals\/([^/]+)\/approve$/);
  const request = approve && requests.find((r) => r.id === approve[1]);
  if (approve && request && method === "POST") {
    if (role !== "owner") return json({ detail: "role not permitted" }, 403);
    if (request.status !== "draft") return json({ detail: "the proposal is no longer a draft", code: "not_draft" }, 409);
    const course = courses.find((c) => c.id === request.course_id)!;
    const wrong = blocker(course);
    if (wrong) return json({ detail: wrong }, 422);
    request.status = "approved";
    Object.assign(course, { status: "published", published_at: new Date().toISOString() });
    return json(proposalView(request));
  }
  return null;
}

export function installCourseAdminMock(): void {
  const real = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const { pathname, searchParams } = new URL(url, window.location.origin);
    const response = route(pathname, searchParams, init);
    if (!response) return real(input, init);
    await new Promise((resolve) => setTimeout(resolve, 200));
    return response;
  };
  console.info("[mock] sample course admin is on: draft courses, groups, publication, and unpublishing are answered in the browser");
}
