/**
 * Sample draft questions for the owner's question queue, answered inside the browser
 * (VITE_MOCK_CORE=1, or `npm run dev:mock`). It stands in for `GET /v1/proposals`,
 * `POST /v1/proposals/{id}/approve`, `POST /v1/modules/{id}/questions` (a hand-written draft),
 * and `PATCH` and `DELETE /v1/questions/{id}` of contracts/core.openapi.yaml. Install it after the course mock (core.ts), whose sample course and
 * documents the drafts cite; the knowledge mock answers the page images.
 *
 * The questions are invented samples about ordinary duty matters, not course content, and carry no
 * medical content. One draft cites a page its document lacks, so approving it fails with a 422 as
 * the service's check does. State lives in memory: a reload brings the drafts back. Like the
 * service, it lets the content owner read the queue and decide, and lets instructors edit and
 * discard; learners and administrators get 403. The mock does not write an audit event.
 */
import type { ChoiceOption, Proposal, Question } from "../questions/types";
import { COURSE_ID, MODULES } from "./core";
import { DOCS } from "./knowledge";

const NOW = Date.now();
const GENERATION = { model: "sample-local-model", provider: "ollama-or-equivalent", prompt_version: "qd-1", locality: "local" as const };

function module(position: number) {
  const found = MODULES.find((m) => m.position === position)!;
  const doc = DOCS.find((d) => d.id === found.document_id)!;
  return { id: found.id, source: { document_id: doc.id, version_id: doc.version }, pages: doc.pages.length };
}

const opt = (id: string, lv: string, correct = false): ChoiceOption => ({ id, text: { lv }, correct });
const id = (n: number, prefix: string) => `${prefix}0000000-0000-4000-8000-${String(n).padStart(12, "0")}`;

interface Seed {
  n: number;
  position: number;
  page: number;
  origin: "ai" | "human";
  version?: number;
  q: Pick<Question, "type" | "text" | "explanation"> & Partial<Pick<Question, "options" | "expected_points" | "grader" | "critical">>;
}

const SEEDS: Seed[] = [
  {
    n: 1, position: 1, page: 3, origin: "ai",
    q: {
      type: "single",
      text: { lv: "Kā labo kļūdu dežūrdaļas žurnālā?" },
      options: [
        opt("a", "Izdzēš kļūdaino ierakstu"),
        opt("b", "Izlabo ar jaunu ierakstu un norādi uz iepriekšējo", true),
        opt("c", "Pārsvītro ierakstu ar zīmuli"),
      ],
      explanation: { lv: "Ieraksts nav labojams; kļūdu izlabo ar jaunu ierakstu un norādi uz iepriekšējo." },
    },
  },
  {
    n: 2, position: 1, page: 5, origin: "ai",
    q: {
      type: "multi",
      text: { lv: "Ko dara, nododot maiņu?" },
      options: [
        opt("a", "Nodod maiņu klātienē", true),
        opt("b", "Pārskata žurnālu kopā ar nākamo dežūrantu", true),
        opt("c", "Parakstās par nodošanu", true),
        opt("d", "Nodod maiņu pa tālruni"),
      ],
      explanation: { lv: "Maiņu nodod klātienē, kopā pārskata žurnālu, un iepriekšējais dežūrants parakstās." },
    },
  },
  {
    n: 3, position: 1, page: 4, origin: "ai",
    q: {
      type: "free_text",
      text: { lv: "Kā rīkojas ar steidzamu ziņojumu un kāpēc?" },
      expected_points: [
        { lv: "Nodod atbildīgajai amatpersonai nekavējoties." },
        { lv: "Negaida nākamo plānoto ziņojumu sanāksmi." },
      ],
      grader: "ai",
      explanation: { lv: "Steidzamus ziņojumus nodod nekavējoties; tikai parastos nodod nākamajā sanāksmē." },
    },
  },
  {
    n: 4, position: 1, page: 6, origin: "human",
    q: {
      type: "single",
      text: { lv: "Cik bieži pārbauda sakarus ar apakšvienībām?" },
      options: [
        opt("a", "Katras maiņas sākumā un beigās", true),
        opt("b", "Reizi nedēļā"),
        opt("c", "Tikai trauksmes gadījumā"),
      ],
      explanation: { lv: "Sakarus pārbauda katras maiņas sākumā un beigās." },
    },
  },
  {
    n: 5, position: 1, page: 6, origin: "ai", version: 2,
    q: {
      type: "single",
      text: { lv: "Ko dara, ja sakaru pārbaude neizdodas?" },
      options: [
        opt("a", "Pārbaudi atkārto un reģistrē žurnālā", true),
        opt("b", "Pārbaudi izlaiž līdz nākamajai maiņai"),
      ],
      explanation: { lv: "Neizdevušos pārbaudi atkārto un reģistrē žurnālā." },
    },
  },
  {
    n: 6, position: 2, page: 2, origin: "ai",
    q: {
      type: "single",
      text: { lv: "Ko sargs pārbauda, pieņemot posteni?" },
      options: [
        opt("a", "Inventāru, sakarus un žurnālu", true),
        opt("b", "Tikai žurnālu"),
        opt("c", "Neko, jo posteni pieņem bez pārbaudes"),
      ],
      explanation: { lv: "Sargs pārbauda inventāru, sakarus un žurnālu un ar parakstu apliecina pieņemšanu." },
    },
  },
  {
    n: 7, position: 2, page: 3, origin: "ai",
    q: {
      type: "free_text",
      text: { lv: "Ko sargs dara trauksmes gadījumā?" },
      expected_points: [{ lv: "Ziņo dežūrdaļai." }, { lv: "Nosauc vietu un notikuma raksturu." }, { lv: "Gaida tālākos norādījumus." }],
      grader: "human",
      explanation: { lv: "Sargs ziņo dežūrdaļai, nosauc vietu un notikuma raksturu un gaida norādījumus." },
    },
  },
  {
    n: 8, position: 2, page: 9, origin: "ai",
    q: {
      type: "single",
      text: { lv: "Kam sargs nodod posteni maiņas beigās?" },
      options: [opt("a", "Nākamajam sargam", true), opt("b", "Nevienam")],
      explanation: { lv: "Šim paraugam avota lapas dokumentā nav." },
    },
  },
];

function build(seed: Seed): { question: Question; proposal: Proposal } {
  const mod = module(seed.position);
  const created = new Date(NOW - (10 - seed.n) * 600_000).toISOString();
  const question: Question = {
    id: id(seed.n, "f1"),
    module_id: mod.id,
    version: seed.version ?? 1,
    status: "draft",
    origin: seed.origin,
    proposal_id: id(seed.n, "f2"),
    critical: false,
    tier: "CLS",
    topics: [],
    source: { ...mod.source, page: seed.page },
    created_by: seed.origin === "ai" ? "service:question-drafter" : "mock-instructor",
    created_at: created,
    updated_at: created,
    approved_by: null,
    approved_at: null,
    ...(seed.origin === "ai" ? { generation: GENERATION } : {}),
    ...seed.q,
  };
  const proposal: Proposal = {
    id: question.proposal_id!,
    kind: "question",
    status: "draft",
    origin: seed.origin,
    proposed_by: question.created_by,
    target_id: question.id,
    course_id: COURSE_ID,
    module_id: mod.id,
    question,
    ...(seed.origin === "ai" ? { generation: GENERATION } : {}),
    created_at: created,
    decided_by: null,
    decided_at: null,
    decision_note: null,
  };
  return { question, proposal };
}

const store = SEEDS.map(build);

/** The course of a module made in the browser (courseAdmin.ts tells), for the proposal of a new question. */
const courseOfModule = new Map<string, string>(MODULES.map((m) => [m.id, COURSE_ID]));
export function registerModule(moduleId: string, courseId: string): void {
  courseOfModule.set(moduleId, courseId);
}

let written = 0;
/** File a hand-written draft with its open proposal, as `POST /v1/modules/{id}/questions` does. */
function write(moduleId: string, body: Partial<Question>, author: string): { question: Question; proposal: Proposal } {
  written += 1;
  const at = new Date().toISOString();
  const question: Question = {
    id: id(900 + written, "f1"),
    module_id: moduleId,
    version: 1,
    status: "draft",
    origin: "human",
    proposal_id: id(900 + written, "f2"),
    type: body.type ?? "single",
    critical: false,
    tier: "CLS",
    level: body.level ?? null,
    text: body.text ?? { lv: "" },
    explanation: body.explanation ?? { lv: "" },
    ...(body.options ? { options: body.options.map((o, i) => ({ ...o, id: o.id || `o${i + 1}` })) } : {}),
    ...(body.expected_points ? { expected_points: body.expected_points, grader: body.grader ?? "human" } : {}),
    source: body.source!,
    topics: [],
    created_by: author,
    created_at: at,
    updated_at: at,
    approved_by: null,
    approved_at: null,
  };
  const proposal: Proposal = {
    id: question.proposal_id!,
    kind: "question",
    status: "draft",
    origin: "human",
    proposed_by: author,
    target_id: question.id,
    course_id: courseOfModule.get(moduleId) ?? COURSE_ID,
    module_id: moduleId,
    question,
    created_at: at,
    decided_by: null,
    decided_at: null,
    decision_note: null,
  };
  return { question, proposal };
}

/** The questions of one module, both statuses, for the course admin mock (courseAdmin.ts). */
export function questionsOfModule(moduleId: string): Question[] {
  return store.map((s) => s.question).filter((q) => q.module_id === moduleId);
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function who(init?: RequestInit): string {
  const name = new Headers(init?.headers).get("Authorization")?.replace(/^Bearer /, "") ?? "learner1";
  return ["learner", "instructor", "owner", "admin"].find((r) => name.startsWith(r)) ?? "learner";
}

function pagesOf(question: Question): number {
  return DOCS.find((d) => d.version === question.source.version_id)?.pages.length ?? 0;
}

/** The checks the service makes before it approves (CNT-02): Latvian text, type rules, a real page. */
function problem(question: Question): string | null {
  if (!question.text.lv.trim() || !question.explanation.lv.trim()) return "the Latvian text is empty";
  if (question.source.page > pagesOf(question)) return "the source page does not exist";
  if (question.type !== "free_text") {
    const right = (question.options ?? []).filter((o) => o.correct).length;
    if ((question.options ?? []).length < 2 || right < 1 || (question.type === "single" && right !== 1)) return "the options break the type rules";
  } else if (!(question.expected_points ?? []).length) {
    return "expected points are missing";
  }
  return null;
}

function route(path: string, query: URLSearchParams, init: RequestInit | undefined): Response | null {
  const base = "/api/core/v1";
  if (!path.startsWith(`${base}/`)) return null;
  const rest = path.slice(base.length);
  const method = (init?.method ?? "GET").toUpperCase();
  const role = who(init);
  const staff = role === "owner" || role === "instructor";

  if (rest === "/proposals" && method === "GET") {
    if (!staff) return json({ detail: "role not permitted" }, 403);
    const status = query.get("status") ?? "draft";
    const list = store
      .map((s) => s.proposal)
      .filter((p) => p.status === status)
      .filter((p) => !query.get("kind") || p.kind === query.get("kind"))
      .filter((p) => !query.get("course_id") || p.course_id === query.get("course_id"))
      .filter((p) => !query.get("module_id") || p.module_id === query.get("module_id"))
      .sort((a, b) => b.created_at.localeCompare(a.created_at));
    return json(list);
  }

  const approve = rest.match(/^\/proposals\/([^/]+)\/approve$/);
  if (approve && method === "POST") {
    if (role !== "owner") return json({ detail: "role not permitted" }, 403);
    const entry = store.find((s) => s.proposal.id === approve[1]);
    if (!entry) return json({ detail: "not found" }, 404);
    if (entry.proposal.status !== "draft") return json({ detail: "this proposal is no longer a draft", code: "not_draft" }, 409);
    const wrong = problem(entry.question);
    if (wrong) return json({ detail: wrong }, 422);
    const at = new Date().toISOString();
    Object.assign(entry.question, { status: "approved", proposal_id: null, approved_by: "mock-owner", approved_at: at });
    Object.assign(entry.proposal, { status: "approved", decided_by: "mock-owner", decided_at: at, question: { ...entry.question } });
    return json(entry.proposal);
  }

  const fresh = rest.match(/^\/modules\/([^/]+)\/questions$/);
  if (fresh && method === "POST") {
    if (!staff) return json({ detail: "role not permitted" }, 403);
    const body = JSON.parse(String(init?.body ?? "{}")) as Partial<Question>;
    if (!body.source || !courseOfModule.has(fresh[1])) return json({ detail: "not found" }, 404);
    const entry = write(fresh[1], body, `mock-${role}`);
    const wrong = problem(entry.question);
    if (wrong) return json({ detail: wrong }, 422);
    store.push(entry);
    return json(entry.question, 201);
  }

  const one = rest.match(/^\/questions\/([^/]+)$/);
  if (one && (method === "PATCH" || method === "DELETE")) {
    if (!staff) return json({ detail: "role not permitted" }, 403);
    const entry = store.find((s) => s.question.id === one[1]);
    if (!entry) return json({ detail: "not found" }, 404);
    if (method === "DELETE") {
      if (entry.question.status !== "draft") return json({ detail: "the question is in use", code: "question_in_use" }, 409);
      store.splice(store.indexOf(entry), 1);
      return new Response(null, { status: 204 });
    }
    const patch = JSON.parse(String(init?.body ?? "{}")) as Partial<Question>;
    if (patch.text && !patch.text.lv?.trim()) return json({ detail: "the Latvian text is empty" }, 422);
    const q = entry.question;
    // An edit of an approved question returns it to draft at the next version (CNT-05, ADR-0015).
    if (q.status === "approved") {
      Object.assign(q, { status: "draft", version: q.version + 1, approved_by: null, approved_at: null, proposal_id: entry.proposal.id });
      Object.assign(entry.proposal, { status: "draft", decided_by: null, decided_at: null });
    }
    Object.assign(q, patch, { updated_at: new Date().toISOString() });
    entry.proposal.question = { ...q };
    return json(q);
  }
  return null;
}

export function installQuestionsMock(): void {
  const real = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const { pathname, searchParams } = new URL(url, window.location.origin);
    const response = route(pathname, searchParams, init);
    if (!response) return real(input, init);
    await new Promise((resolve) => setTimeout(resolve, 200));
    return response;
  };
  console.info("[mock] sample draft questions are on: the owner's queue, hand-written drafts, edits, discards, and approvals are answered in the browser");
}
