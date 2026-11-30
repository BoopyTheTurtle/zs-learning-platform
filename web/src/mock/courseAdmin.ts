/**
 * Sample data for the course admin pages, answered inside the browser (VITE_MOCK_CORE=1, or
 * `npm run dev:mock`). It stands in, for staff only, for `GET /v1/catalog/courses`, `/v1/courses/{id}`,
 * `PATCH /v1/courses/{id}`, `POST /v1/courses/{id}/unpublish`, `GET /v1/groups`,
 * `GET /v1/modules/{id}/questions`, `POST /v1/proposals` of kind `course_publication` and its approval,
 * `POST /v1/modules/{id}/question-drafts`, and course building (`POST /v1/courses`,
 * `POST /v1/courses/{id}/modules`, `PUT /v1/courses/{id}/modules/order`, `PATCH` and `DELETE
 * /v1/modules/{id}`), and a module test's settings (`GET /v1/modules/{id}/test`, `PATCH
 * /v1/tests/{id}`; the learner's sample test in coreTest.ts keeps its own fixed pass mark), and
 * a final test an instructor composes (`POST /v1/courses/{id}/final-test`, `GET`, `PATCH`, and
 * `DELETE /v1/tests/{id}`; it is separate from the learner's sample final test in coreTest.ts) of
 * contracts/core.openapi.yaml. Learners fall through to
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
import { DOCS } from "./knowledge";
import { questionsOfModule, registerModule } from "./questions";

const EMPTY_ID = "c0000000-0000-4000-8000-000000000002";
const GROUPS = [
  { id: "g-1", label: "Grupa Alfa", member_role: "instructor" },
  { id: "g-2", label: "Grupa Bravo", member_role: "instructor" },
];

interface MockModule {
  id: string;
  course_id: string;
  position: number;
  title: { lv: string; en: string };
  outcomes?: string | null;
  document_id: string;
  version_id: string;
  page_count: number;
  test_id: string;
}

interface MockCourse {
  id: string;
  title: { lv: string; en: string };
  description?: { lv: string; en: string } | null;
  safety_critical?: boolean;
  status: "draft" | "published";
  group_ids: string[];
  modules: MockModule[];
  published_at: string | null;
  final?: MockFinal | null;
}

type MockComposition = { mode: "pick"; question_ids: string[] } | { mode: "random_per_module"; per_module: { module_id: string; count: number }[] };

interface MockFinal {
  id: string;
  pass_mark_percent: number;
  max_attempts: number | null;
  composition: MockComposition;
}

/** Core's check of a composition: approved questions of this course, or modules of this course. */
function compositionProblem(course: MockCourse, composition: MockComposition | undefined): string | null {
  if (!composition) return "composition is required";
  const approved = new Set(course.modules.flatMap((m) => questionsOfModule(m.id).filter((q) => q.status === "approved").map((q) => q.id)));
  if (composition.mode === "pick") {
    if (!composition.question_ids?.length) return "mode pick lists at least one question in `question_ids`";
    return composition.question_ids.every((id) => approved.has(id)) ? null : "pick approved questions from this course's modules";
  }
  if (!composition.per_module?.length) return "mode random_per_module lists at least one module in `per_module`";
  return composition.per_module.every((e) => course.modules.some((m) => m.id === e.module_id)) ? null : "list modules of this course";
}

function finalView(course: MockCourse, final: MockFinal) {
  const approvedOf = (moduleId: string) => questionsOfModule(moduleId).filter((q) => q.status === "approved");
  const all = new Set(course.modules.flatMap((m) => approvedOf(m.id).map((q) => q.id)));
  const picked = final.composition.mode === "pick" ? final.composition.question_ids : [];
  return {
    id: final.id,
    course_id: course.id,
    kind: "final",
    module_id: null,
    pass_mark_percent: final.pass_mark_percent,
    max_attempts: final.max_attempts,
    composition: final.composition,
    ...(final.composition.mode === "pick"
      ? { question_count: picked.filter((id) => all.has(id)).length, unavailable_question_ids: picked.filter((id) => !all.has(id)) }
      : { question_count: final.composition.per_module.reduce((sum, e) => sum + approvedOf(e.module_id).length, 0) }),
  };
}

let made = 0;
/** A fresh UUID-shaped ID for a course (`c`), a module (`a`), or its test (`e`) made in the browser. */
function newId(prefix: string): string {
  made += 1;
  return `${prefix}0000000-0000-4000-8000-9${String(made).padStart(11, "0")}`;
}

/** Pass mark and attempt limit by test id; a test nobody has set has core's defaults. */
const testSettings = new Map<string, { pass_mark_percent: number; max_attempts: number | null }>();

function testView(module: MockModule) {
  return {
    id: module.test_id,
    course_id: module.course_id,
    kind: "module",
    module_id: module.id,
    ...(testSettings.get(module.test_id) ?? { pass_mark_percent: 80, max_attempts: null }),
    question_count: questionsOfModule(module.id).filter((q) => q.status === "approved").length,
  };
}

function renumber(course: MockCourse): void {
  course.modules = course.modules.map((m, i) => ({ ...m, position: i + 1 }));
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
    description: course.description ?? null,
    safety_critical: course.safety_critical ?? false,
    medical_review: "not_performed",
    status: course.status,
    group_ids: course.group_ids,
    modules: course.modules,
    final_test_id: course.final?.id ?? null,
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

  const body = () => JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
  const forbidden = () => json({ detail: "role not permitted" }, 403);
  const locked = () => json({ detail: "a published course cannot change this way", code: "course_published" }, 409);

  if (rest === "/courses" && method === "POST") {
    if (role !== "instructor") return forbidden();
    const sent = body() as { title?: { lv?: string; en?: string }; description?: { lv: string; en: string }; safety_critical?: boolean };
    if (!sent.title?.lv) return json({ detail: "title.lv is required" }, 422);
    const course: MockCourse = {
      id: newId("c"),
      title: { lv: sent.title.lv, en: sent.title.en ?? "" },
      description: sent.description ?? null,
      safety_critical: sent.safety_critical ?? false,
      status: "draft",
      group_ids: [],
      modules: [],
      published_at: null,
    };
    courses.push(course);
    return json(detail(course), 201);
  }

  const building = rest.match(/^\/courses\/([^/]+)\/modules(\/order)?$/);
  if (building) {
    const course = courses.find((c) => c.id === building[1]);
    if (!course) return json({ detail: "not found" }, 404);
    if (role !== "instructor") return forbidden();
    if (course.status === "published") return locked();
    if (!building[2] && method === "POST") {
      const sent = body() as { title: { lv: string; en?: string }; outcomes?: string; document_id: string };
      // Like core: the document must exist and be current. Every sample document is published.
      const doc = DOCS.find((d) => d.id === sent.document_id);
      if (!doc) return json({ detail: "no such document, or no current approved version of it", code: "unknown_document" }, 422);
      const module: MockModule = {
        id: newId("a"),
        course_id: course.id,
        position: course.modules.length + 1,
        title: { lv: sent.title.lv, en: sent.title.en ?? "" },
        outcomes: sent.outcomes?.trim() || null,
        document_id: doc.id,
        version_id: doc.version,
        page_count: doc.pages.length,
        test_id: newId("e"),
      };
      course.modules = [...course.modules, module];
      registerModule(module.id, course.id);
      return json(module, 201);
    }
    if (building[2] && method === "PUT") {
      const ids = (body() as { module_ids?: string[] }).module_ids ?? [];
      if ([...ids].sort().join() !== course.modules.map((m) => m.id).sort().join()) {
        return json({ detail: "list every module of the course exactly once" }, 422);
      }
      course.modules = ids.map((id) => course.modules.find((m) => m.id === id)!);
      renumber(course);
      return json(course.modules);
    }
  }

  const composing = rest.match(/^\/courses\/([^/]+)\/final-test$/);
  if (composing && method === "POST") {
    const course = courses.find((c) => c.id === composing[1]);
    if (!course) return json({ detail: "not found" }, 404);
    if (role !== "instructor") return forbidden();
    if (course.final) return json({ detail: "the course already has a final test", code: "final_test_exists" }, 409);
    const sent = body() as { pass_mark_percent?: number; max_attempts?: number | null; composition?: MockComposition };
    const wrong = compositionProblem(course, sent.composition);
    if (wrong) return json({ detail: wrong }, 422);
    course.final = {
      id: newId("f"),
      pass_mark_percent: sent.pass_mark_percent ?? 80,
      max_attempts: "max_attempts" in sent ? (sent.max_attempts ?? null) : 2,
      composition: sent.composition!,
    };
    return json(finalView(course, course.final), 201);
  }
  const finalOf = rest.match(/^\/tests\/([^/]+)$/);
  const finalCourse = finalOf && courses.find((c) => c.final?.id === finalOf[1]);
  if (finalCourse && finalCourse.final) {
    if (method === "GET") return json(finalView(finalCourse, finalCourse.final));
    if (role !== "instructor") return forbidden();
    if (method === "DELETE") {
      finalCourse.final = null;
      return new Response(null, { status: 204 });
    }
    if (method === "PATCH") {
      const sent = body() as { pass_mark_percent?: number; max_attempts?: number | null; composition?: MockComposition };
      if (sent.composition) {
        const wrong = compositionProblem(finalCourse, sent.composition);
        if (wrong) return json({ detail: wrong }, 422);
        finalCourse.final.composition = sent.composition;
      }
      if (sent.pass_mark_percent !== undefined) finalCourse.final.pass_mark_percent = sent.pass_mark_percent;
      if ("max_attempts" in sent) finalCourse.final.max_attempts = sent.max_attempts ?? null;
      return json(finalView(finalCourse, finalCourse.final));
    }
  }

  const tested = rest.match(/^\/modules\/([^/]+)\/test$/);
  if (tested && method === "GET") {
    const module = courses.flatMap((c) => c.modules).find((m) => m.id === tested[1]);
    return module ? json(testView(module)) : json({ detail: "not found" }, 404);
  }
  const setting = rest.match(/^\/tests\/([^/]+)$/);
  if (setting && method === "PATCH") {
    const module = courses.flatMap((c) => c.modules).find((m) => m.test_id === setting[1]);
    if (!module) return null; // a final test: not this mock's
    if (role !== "instructor") return forbidden();
    const sent = body() as { pass_mark_percent?: number; max_attempts?: number | null };
    const mark = sent.pass_mark_percent ?? testView(module).pass_mark_percent;
    if (!Number.isInteger(mark) || mark < 1 || mark > 100) return json({ detail: "pass_mark_percent must be 1 to 100" }, 422);
    const limit = "max_attempts" in sent ? (sent.max_attempts ?? null) : testView(module).max_attempts;
    if (limit !== null && (!Number.isInteger(limit) || limit < 1)) return json({ detail: "max_attempts must be at least 1" }, 422);
    testSettings.set(module.test_id, { pass_mark_percent: mark, max_attempts: limit });
    return json(testView(module));
  }

  const shaped = rest.match(/^\/modules\/([^/]+)$/);
  if (shaped && (method === "PATCH" || method === "DELETE")) {
    const course = courses.find((c) => c.modules.some((m) => m.id === shaped[1]));
    if (!course) return json({ detail: "not found" }, 404);
    if (role !== "instructor") return forbidden();
    if (course.status === "published") return locked();
    if (method === "DELETE") {
      course.modules = course.modules.filter((m) => m.id !== shaped[1]);
      renumber(course);
      return new Response(null, { status: 204 });
    }
    const sent = body() as { title?: { lv: string; en?: string }; outcomes?: string | null };
    course.modules = course.modules.map((m) =>
      m.id !== shaped[1]
        ? m
        : {
            ...m,
            ...(sent.title ? { title: { lv: sent.title.lv, en: sent.title.en ?? "" } } : {}),
            ...("outcomes" in sent ? { outcomes: (sent.outcomes ?? "").trim() || null } : {}),
          },
    );
    return json(course.modules.find((m) => m.id === shaped[1]));
  }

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
  console.info("[mock] sample course admin is on: draft courses, course building, groups, publication, and unpublishing are answered in the browser");
}
