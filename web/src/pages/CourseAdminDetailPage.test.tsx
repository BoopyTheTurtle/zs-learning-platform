// The course admin detail page (CNT-02, ADR-0015) against a stubbed core: no network, and the page
// viewer stubbed. What core does with a publication (the rule, the audit event) belongs to core's
// tests; here the page must call the right operations, with the right roles, and say plainly why a
// course cannot be published.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import { ApiError } from "../auth/api";
import type { Role } from "../auth/types";
import type { Proposal, Question } from "../questions/types";
import { routes, visibleTo } from "../routes";
import CourseAdminDetailPage from "./CourseAdminDetailPage";

const COURSE = "c0000000-0000-4000-8000-000000000001";
const MODULE_1 = "a0000000-0000-4000-8000-000000000001";
const MODULE_2 = "a0000000-0000-4000-8000-000000000002";

const auth = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  hasRole: vi.fn(),
  knowledge: vi.fn((_path: string) => new Promise<unknown>(() => undefined)), // the question detail's slide: loading, forever
  user: undefined as { sub: string; roles: string[]; clearance: string } | undefined,
}));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../knowledge/PageViewer", () => ({
  default: ({ versionId, page }: { versionId: string; page: number }) => <div data-testid="viewer">{`${versionId}#${page}`}</div>,
}));

function question(n: number, moduleId: string, status: "draft" | "approved", origin: "ai" | "human" = "ai"): Question {
  return {
    id: `q-${n}`,
    module_id: moduleId,
    version: 1,
    status,
    origin,
    type: "single",
    critical: false,
    tier: "CLS",
    text: { lv: `Jautājums ${n}` },
    explanation: { lv: "Paskaidrojums" },
    source: { document_id: "d-1", version_id: "v-1", page: 1 },
    topics: [],
    created_by: "service:drafter",
    created_at: "2026-10-29T10:00:00Z",
    updated_at: "2026-10-29T10:00:00Z",
  };
}

function course(over: Record<string, unknown> = {}) {
  return {
    id: COURSE,
    title: { lv: "Paraugkurss", en: "Sample course" },
    safety_critical: false,
    medical_review: "not_performed",
    status: "draft",
    group_ids: [] as string[],
    final_test_id: null,
    modules: [
      { id: MODULE_1, course_id: COURSE, position: 1, title: { lv: "Pirmais modulis", en: "First module" }, document_id: "d-1", version_id: "v-1", page_count: 12, test_id: "t-1" },
      { id: MODULE_2, course_id: COURSE, position: 2, title: { lv: "Otrais modulis", en: "Second module" }, document_id: "d-2", version_id: "v-2", page_count: null, test_id: "t-2" },
    ],
    ...over,
  };
}

const GROUPS = [
  { id: "g-1", label: "Grupa Alfa", member_role: "instructor" },
  { id: "g-2", label: "Grupa Bravo", member_role: "instructor" },
];

let state: {
  course: ReturnType<typeof course>;
  questions: Record<string, Question[]>;
  open: Proposal[];
  groups: typeof GROUPS;
  /** The document service's documents, by ID, with their audiences (DOC-06). */
  audiences: Record<string, string[]>;
  /** The drafting job the stub core knows (#242); null: the module never had one. */
  job: Record<string, unknown> | null;
};

function setRoles(...roles: Role[]) {
  auth.hasRole.mockImplementation((...wanted: Role[]) => wanted.some((r) => roles.includes(r)));
}

beforeEach(() => {
  setRoles("content_owner");
  state = {
    course: course(),
    questions: {
      [MODULE_1]: [question(1, MODULE_1, "draft"), question(2, MODULE_1, "draft", "human"), question(3, MODULE_1, "approved")],
      [MODULE_2]: [question(4, MODULE_2, "draft")],
    },
    open: [],
    groups: GROUPS,
    audiences: { "d-1": [], "d-2": [] },
    job: null,
  };
  auth.knowledge.mockImplementation(async (path: string) => {
    if (path === "/v1/documents") return Object.entries(state.audiences).map(([id, audience]) => ({ id, audience }));
    throw new ApiError(404, "not found");
  });
  auth.get.mockImplementation(async (path: string) => {
    if (path === `/v1/courses/${COURSE}`) return state.course;
    if (path === "/v1/groups") return state.groups;
    const asked = path.match(/^\/v1\/modules\/([^/]+)\/questions$/);
    if (asked) return state.questions[asked[1]] ?? [];
    if (path.startsWith("/v1/proposals?")) return state.open;
    if (/^\/v1\/modules\/[^/]+\/drafting-job$/.test(path) || path === "/v1/drafting-jobs/j-1") {
      if (state.job) return state.job;
    }
    throw new ApiError(404, "not found");
  });
  auth.post.mockResolvedValue({});
  auth.patch.mockImplementation(async (_path: string, body: { group_ids: string[] }) => ({ ...state.course, ...body }));
});

afterEach(async () => {
  cleanup();
  vi.clearAllMocks();
  await i18n.changeLanguage("lv");
});

async function open() {
  render(
    <MemoryRouter initialEntries={[`/admin/courses/${COURSE}`]}>
      <Routes>
        <Route path="/admin/courses/:courseId" element={<CourseAdminDetailPage />} />
      </Routes>
    </MemoryRouter>,
  );
  await screen.findByRole("heading", { level: 1, name: "Paraugkurss" });
  // Ready once every module has shown its counts.
  await waitFor(() => expect(screen.getAllByText(/^Apstiprināti: \d+$/).length).toBe(state.course.modules.length));
}

function job(status: string, over: Record<string, unknown> = {}) {
  return { id: "j-1", module_id: MODULE_1, kind: "questions", status, request: null, requested_by: "u-1", progress: null, result: null, error: null, ...over };
}

/** Core files a job and answers 202 with it; the status route then shows it done with the result. */
function drafted(result: unknown) {
  auth.post.mockImplementationOnce(async () => {
    state.job = job("done", { result });
    return job("queued");
  });
}

function moduleCard(name: RegExp) {
  return screen.getByRole("region", { name });
}

describe("course admin detail", () => {
  it("shows each module with its deck and its draft and approved counts", async () => {
    await open();
    const first = moduleCard(/1\. modulis: Pirmais modulis/);
    expect(within(first).getByText("Prezentācija: 12 slaidu")).toBeTruthy();
    expect(within(first).getByText("Melnraksti: 2")).toBeTruthy();
    expect(within(first).getByText("Apstiprināti: 1")).toBeTruthy();
    const second = moduleCard(/2\. modulis: Otrais modulis/);
    expect(within(second).getByText("Prezentācija: slaidu skaits nav zināms")).toBeTruthy();
    expect(within(second).getByText("Apstiprināti: 0")).toBeTruthy();
    expect(within(second).getByText("Nav apstiprinātu jautājumu")).toBeTruthy();
  });

  it("opens the slides of the module deck in the shared viewer", async () => {
    await open();
    await userEvent.click(within(moduleCard(/1\. modulis/)).getByRole("button", { name: "Skatīt slaidus" }));
    expect(screen.getByTestId("viewer").textContent).toBe("v-1#1");
  });

  it("lists the module's questions with status and origin", async () => {
    await open();
    const first = moduleCard(/1\. modulis/);
    await userEvent.click(within(first).getByText(/Moduļa jautājumi \(3\)/));
    const item = within(first).getByText("Jautājums 2").closest("li")!;
    expect(within(item).getByText("melnraksts")).toBeTruthy();
    expect(within(item).getByText("Cilvēka rakstīts")).toBeTruthy();
  });

  it("links the owner to the question queue filtered to the module (CNT-02)", async () => {
    await open();
    const link = within(moduleCard(/2\. modulis/)).getByRole("link", { name: "Atvērt jautājumu rindā" });
    expect(link.getAttribute("href")).toBe(`/questions?course=${COURSE}&module=${MODULE_2}`);
  });

  it("gives an instructor no queue link: the queue is the owner's", async () => {
    setRoles("instructor");
    await open();
    expect(screen.queryByRole("link", { name: "Atvērt jautājumu rindā" })).toBeNull();
  });
});

describe("drafting questions", () => {
  const result = {
    proposals: [{ id: "p-1" }, { id: "p-2" }, { id: "p-3" }],
    rejected: [
      { code: "quote_not_found", count: 2 },
      { code: "source_page_missing", count: 1 },
    ],
    generation: { model: "sample-model", provider: "sample-provider", locality: "local" },
  };

  it("calls the human-triggered endpoint and reports what was saved and rejected, and why", async () => {
    drafted(result);
    await open();
    await userEvent.click(within(moduleCard(/1\. modulis/)).getByRole("button", { name: "Sagatavot jautājumu melnrakstus" }));

    await waitFor(() => expect(auth.post).toHaveBeenCalledWith(`/v1/modules/${MODULE_1}/question-drafts`));
    const note = await screen.findByText(/Saglabāti 3 melnraksti/);
    expect(note.textContent).toContain("Noraidīti 3:");
    expect(screen.getByText("2 × pareizā atbilde nav citēta no slaida")).toBeTruthy();
    expect(screen.getByText("1 × avota slaida dokumentā nav")).toBeTruthy();
    expect(screen.getByText("Modelis: sample-model (sample-provider)")).toBeTruthy();
  });

  it("reloads the module's questions after a run, so the counts follow", async () => {
    drafted(result);
    await open();
    state.questions[MODULE_2] = [question(4, MODULE_2, "draft"), question(5, MODULE_2, "draft"), question(6, MODULE_2, "draft")];
    await userEvent.click(within(moduleCard(/2\. modulis/)).getByRole("button", { name: "Sagatavot jautājumu melnrakstus" }));
    expect(await within(moduleCard(/2\. modulis/)).findByText("Melnraksti: 3")).toBeTruthy();
  });

  it("says none was rejected when the validator dropped nothing", async () => {
    drafted({ ...result, proposals: [{ id: "p-1" }], rejected: [] });
    await open();
    await userEvent.click(within(moduleCard(/1\. modulis/)).getByRole("button", { name: "Sagatavot jautājumu melnrakstus" }));
    expect((await screen.findByText(/Saglabāts 1 melnraksts/)).textContent).toContain("Nekas netika noraidīts.");
  });

  it("explains an AI switch that is off, and does not invent drafts", async () => {
    auth.post.mockRejectedValueOnce(new ApiError(503, "Service Unavailable", { code: "ai_disabled", detail: "the AI switch is off" }));
    await open();
    await userEvent.click(within(moduleCard(/1\. modulis/)).getByRole("button", { name: "Sagatavot jautājumu melnrakstus" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/Mākslīgā intelekta slēdzis ir izslēgts/);
    expect(screen.queryByText(/Saglabāt/)).toBeNull();
  });

  it("explains an unavailable gateway", async () => {
    auth.post.mockRejectedValueOnce(new ApiError(503, "Service Unavailable", { code: "ai_unavailable" }));
    await open();
    await userEvent.click(within(moduleCard(/1\. modulis/)).getByRole("button", { name: "Sagatavot jautājumu melnrakstus" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/pakalpojums nav pieejams/);
  });

  it("AUT-02: sends the count, free-text count, levels, and pages the instructor sets", async () => {
    setRoles("instructor");
    drafted(result);
    await open();
    const card = moduleCard(/1\. modulis/);
    await userEvent.click(within(card).getByText("Vadīt sagatavošanu"));
    await userEvent.clear(within(card).getByLabelText("Jautājumu skaits (1 līdz 20)"));
    await userEvent.type(within(card).getByLabelText("Jautājumu skaits (1 līdz 20)"), "5");
    await userEvent.clear(within(card).getByLabelText("No tiem brīvās atbildes"));
    await userEvent.type(within(card).getByLabelText("No tiem brīvās atbildes"), "1");
    await userEvent.click(within(card).getByLabelText("1 atcerēties"));
    await userEvent.type(within(card).getByLabelText("No"), "2");
    await userEvent.type(within(card).getByLabelText("Līdz"), "4");
    await userEvent.click(within(card).getByRole("button", { name: "Sagatavot ar šiem iestatījumiem" }));
    await waitFor(() =>
      expect(auth.post).toHaveBeenCalledWith(`/v1/modules/${MODULE_1}/question-drafts`, {
        count: 5,
        free_text_count: 1,
        levels: [2, 3],
        pages: { first: 2, last: 4 },
      }),
    );
  });

  it("AUT-02: refuses a free-text count above the count, and a page range outside the deck, before any call", async () => {
    setRoles("instructor");
    await open();
    const card = moduleCard(/1\. modulis/);
    await userEvent.click(within(card).getByText("Vadīt sagatavošanu"));
    await userEvent.clear(within(card).getByLabelText("No tiem brīvās atbildes"));
    await userEvent.type(within(card).getByLabelText("No tiem brīvās atbildes"), "9");
    await userEvent.click(within(card).getByRole("button", { name: "Sagatavot ar šiem iestatījumiem" }));
    expect((await within(card).findByRole("alert")).textContent).toContain("Brīvo atbilžu skaits");
    await userEvent.clear(within(card).getByLabelText("No tiem brīvās atbildes"));
    await userEvent.type(within(card).getByLabelText("No tiem brīvās atbildes"), "2");
    await userEvent.type(within(card).getByLabelText("No"), "1");
    await userEvent.type(within(card).getByLabelText("Līdz"), "13");
    await userEvent.click(within(card).getByRole("button", { name: "Sagatavot ar šiem iestatījumiem" }));
    expect((await within(card).findByRole("alert")).textContent).toContain("slaidu numurus");
    expect(auth.post).not.toHaveBeenCalled();
  });

  it("AUT-04, CNT-03: shows the pages the AI read, the pages it did not, and each rejected draft", async () => {
    drafted({
      ...result,
      rejected: [{ code: "duplicate", count: 1 }],
      rejected_drafts: [{ code: "duplicate", page: 3, text: "Kas jādara vispirms?" }],
      pages_sent: [
        { first: 1, last: 2 },
        { first: 4, last: 4 },
      ],
      pages_not_sent: [3],
    });
    await open();
    await userEvent.click(within(moduleCard(/1\. modulis/)).getByRole("button", { name: "Sagatavot jautājumu melnrakstus" }));
    expect(await screen.findByText("MI izlasītie slaidi: 1–2, 4.")).toBeTruthy();
    expect(screen.getByText("Slaidi bez teksta, nav nosūtīti: 3.")).toBeTruthy();
    const list = screen.getByText("1 noraidīts melnraksts ar iemeslu").closest("details")!;
    expect(list.textContent).toContain("modulim jau ir šāds jautājums");
    expect(list.textContent).toContain("3. slaids");
    expect(list.textContent).toContain("Kas jādara vispirms?");
  });

  it("AUT-02: asks for one more like a question, harder, or easier, by its seed", async () => {
    setRoles("instructor");
    drafted(result);
    await open();
    const card = moduleCard(/1\. modulis/);
    await userEvent.click(within(card).getByText(/Moduļa jautājumi \(3\)/));
    const item = within(card).getByText("Jautājums 2").closest("li")!;
    await userEvent.click(within(item).getByRole("button", { name: "Atvērt" }));
    await userEvent.click(within(card).getByRole("button", { name: "Grūtāks" }));
    await waitFor(() =>
      expect(auth.post).toHaveBeenCalledWith(`/v1/modules/${MODULE_1}/question-drafts`, {
        count: 1,
        seed: { question_id: state.questions[MODULE_1][1].id, direction: "harder" },
      }),
    );
  });
});

describe("drafting as a job (#242)", () => {
  const running = job("running", { progress: { ranges_total: 3, ranges_done: 1 } });

  it("AUT-02: shows a running job after a reload, with its progress, then its result", async () => {
    state.job = running;
    auth.get.mockImplementation(async (path: string) => {
      if (path === `/v1/courses/${COURSE}`) return state.course;
      if (path === "/v1/groups") return state.groups;
      if (path.startsWith("/v1/modules/") && path.endsWith("/drafting-job")) {
        if (path.includes(MODULE_1)) return running;
        throw new ApiError(404, "not found");
      }
      if (path === "/v1/drafting-jobs/j-1") return job("done", { result: { proposals: [{ id: "p-1" }], rejected: [], generation: { model: "m", provider: "p", locality: "local" } } });
      const asked = path.match(/^\/v1\/modules\/([^/]+)\/questions$/);
      if (asked) return state.questions[asked[1]] ?? [];
      if (path.startsWith("/v1/proposals?")) return state.open;
      throw new ApiError(404, "not found");
    });
    await open();
    const card = moduleCard(/1\. modulis/);
    expect(await within(card).findByText(/Apstrādāti 1 no 3 slaidu posmiem/)).toBeTruthy();
    expect(within(card).getAllByRole("button", { name: "Sagatavo…" }).every((b) => (b as HTMLButtonElement).disabled)).toBe(true);
    expect(await within(card).findByText(/Saglabāts 1 melnraksts/, undefined, { timeout: 5000 })).toBeTruthy();
  });

  it("AUT-02: a failed job says why, in words", async () => {
    auth.post.mockImplementationOnce(async () => {
      state.job = job("failed", { error: { code: "interrupted" } });
      return job("queued");
    });
    await open();
    await userEvent.click(within(moduleCard(/1\. modulis/)).getByRole("button", { name: "Sagatavot jautājumu melnrakstus" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/pārstartēts/);
  });

  it.each([
    ["deck_not_readable", /neļauj jums lasīt šī moduļa dokumenta tekstu/],
    ["deck_empty", /nav teksta, no kā sagatavot/],
  ])("AUT-02, DOC-06: a job that failed on the deck says so (%s, #341)", async (code, words) => {
    auth.post.mockImplementationOnce(async () => {
      state.job = job("failed", { error: { code } });
      return job("queued");
    });
    await open();
    await userEvent.click(within(moduleCard(/1\. modulis/)).getByRole("button", { name: "Sagatavot jautājumu melnrakstus" }));
    const alert = (await screen.findByRole("alert")).textContent;
    expect(alert).toMatch(words);
    expect(alert).not.toMatch(/nav pieejams/);
  });

  it("AUT-02: a second request while one runs says so", async () => {
    auth.post.mockRejectedValueOnce(new ApiError(409, "Conflict", { code: "drafting_in_progress", detail: "queued or running" }));
    await open();
    await userEvent.click(within(moduleCard(/1\. modulis/)).getByRole("button", { name: "Sagatavot jautājumu melnrakstus" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/jau tiek gatavoti/);
  });
});

describe("publication", () => {
  it("disables Publish and names the modules without an approved question", async () => {
    await open();
    const button = screen.getByRole("button", { name: "Publicēt" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    const reason = document.getElementById("ca-publish-reason")!;
    expect(reason.textContent).toContain("Publicēt nevar. Šim modulim vēl nav apstiprināta jautājuma:");
    expect(within(reason).getByText("2. modulis: Otrais modulis")).toBeTruthy();
    expect(within(reason).queryByText(/Pirmais modulis/)).toBeNull();
    expect(button.getAttribute("aria-describedby")).toBe("ca-publish-reason");
  });

  it("lists several modules in the plural", async () => {
    state.questions[MODULE_1] = [question(1, MODULE_1, "draft")];
    await open();
    const reason = document.getElementById("ca-publish-reason")!;
    expect(reason.textContent).toContain("Šiem moduļiem vēl nav apstiprināta jautājuma:");
    expect(within(reason).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "1. modulis: Pirmais modulis",
      "2. modulis: Otrais modulis",
    ]);
  });

  it("uses Latvian's zero form for counts such as 11 and 16, never the English fallback", async () => {
    const modules = Array.from({ length: 16 }, (_, i) => ({
      id: `m-${i + 1}`, course_id: COURSE, position: i + 1, title: { lv: `Modulis ${i + 1}`, en: `Module ${i + 1}` },
      document_id: `d-${i}`, version_id: `v-${i}`, page_count: 10, test_id: `t-${i}`,
    }));
    state.course = course({ modules });
    state.questions = {};
    render(
      <MemoryRouter initialEntries={[`/admin/courses/${COURSE}`]}>
        <Routes>
          <Route path="/admin/courses/:courseId" element={<CourseAdminDetailPage />} />
        </Routes>
      </MemoryRouter>,
    );
    await screen.findByRole("heading", { level: 1, name: "Paraugkurss" });
    await waitFor(() => expect(document.getElementById("ca-publish-reason")?.textContent).toContain("Šiem moduļiem vēl nav"));
    expect(within(document.getElementById("ca-publish-reason")!).getAllByRole("listitem").length).toBe(16);
  });

  it("says a course without modules cannot be published", async () => {
    state.course = course({ modules: [] });
    render(
      <MemoryRouter initialEntries={[`/admin/courses/${COURSE}`]}>
        <Routes>
          <Route path="/admin/courses/:courseId" element={<CourseAdminDetailPage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByText("Publicēt nevar: kursā nav moduļu.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Publicēt" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("lets the owner publish: a proposal, then its approval (the audit event is core's)", async () => {
    state.questions[MODULE_2] = [question(4, MODULE_2, "approved")];
    auth.post.mockImplementation(async (path: string) => (path === "/v1/proposals" ? { id: "prop-1" } : {}));
    await open();
    const button = screen.getByRole("button", { name: "Publicēt" }) as HTMLButtonElement;
    expect(button.disabled).toBe(false);
    await userEvent.click(button);

    await waitFor(() => expect(auth.post).toHaveBeenCalledTimes(2));
    expect(auth.post).toHaveBeenNthCalledWith(1, "/v1/proposals", { kind: "course_publication", course_id: COURSE });
    expect(auth.post).toHaveBeenNthCalledWith(2, "/v1/proposals/prop-1/approve", {});
    expect(await screen.findByText("Kurss publicēts.")).toBeTruthy();
  });

  it("approves the instructor's open request instead of making another", async () => {
    state.questions[MODULE_2] = [question(4, MODULE_2, "approved")];
    state.open = [{ id: "prop-9", kind: "course_publication", status: "draft", origin: "human", proposed_by: "zs-g3y8s2a7", target_id: COURSE, course_id: COURSE, created_at: "2026-10-29T10:00:00Z" }];
    await open();
    expect(screen.getByText(/Publicēšana ir pieprasīta/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Publicēt" }));
    await waitFor(() => expect(auth.post).toHaveBeenCalledTimes(1));
    expect(auth.post).toHaveBeenCalledWith("/v1/proposals/prop-9/approve", {});
  });

  it("shows core's refusal plainly when it refuses a course the page thought ready", async () => {
    state.questions[MODULE_2] = [question(4, MODULE_2, "approved")];
    auth.post.mockRejectedValueOnce(new ApiError(422, "Unprocessable", { detail: "every module needs an approved question" }));
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Publicēt" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Publicēt nevar: ne katram modulim ir apstiprināts jautājums.");
    expect(alert.textContent).toContain("Serveris atbild: every module needs an approved question");
  });

  it("has an instructor ask, never approve (PRN-07)", async () => {
    setRoles("instructor");
    state.questions[MODULE_2] = [question(4, MODULE_2, "approved")];
    await open();
    expect(screen.queryByRole("button", { name: "Publicēt" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Pieprasīt publicēšanu" }));
    await waitFor(() => expect(auth.post).toHaveBeenCalledTimes(1));
    expect(auth.post).toHaveBeenCalledWith("/v1/proposals", { kind: "course_publication", course_id: COURSE });
    expect(await screen.findByText(/Satura atbildīgā persona to redzēs savā rindā/)).toBeTruthy();
  });

  it("disables the instructor's request while one is open", async () => {
    setRoles("instructor");
    state.questions[MODULE_2] = [question(4, MODULE_2, "approved")];
    state.open = [{ id: "prop-9", kind: "course_publication", status: "draft", origin: "human", proposed_by: "x", target_id: COURSE, course_id: COURSE, created_at: "2026-10-29T10:00:00Z" }];
    await open();
    expect((screen.getByRole("button", { name: "Pieprasīt publicēšanu" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Pieprasījums jau nosūtīts/)).toBeTruthy();
  });

  it("unpublishes only after the owner confirms", async () => {
    state.course = course({ status: "published", group_ids: ["g-1"], published_at: "2026-10-29T10:00:00Z" });
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Atsaukt publicēšanu" }));
    expect(auth.post).not.toHaveBeenCalled();
    expect(screen.getByText(/Audzēkņi kursu uzreiz vairs neredzēs/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Jā, atsaukt" }));
    await waitFor(() => expect(auth.post).toHaveBeenCalledWith(`/v1/courses/${COURSE}/unpublish`));
    expect(await screen.findByText("Kurss atkal ir melnraksts.")).toBeTruthy();
  });

  it("warns that a course without a group is seen by nobody", async () => {
    await open();
    expect(screen.getByText(/neviens audzēknis to neredzēs/)).toBeTruthy();
  });
});

describe("groups", () => {
  it("lets an instructor assign groups through the course PATCH", async () => {
    setRoles("instructor");
    await open();
    await userEvent.click(screen.getByLabelText("Grupa Bravo"));
    await userEvent.click(screen.getByRole("button", { name: "Saglabāt grupas" }));
    await waitFor(() => expect(auth.patch).toHaveBeenCalledWith(`/v1/courses/${COURSE}`, { group_ids: ["g-2"] }));
    expect(await screen.findByText("Grupas saglabātas.")).toBeTruthy();
    // The warning about a course no learner sees goes away.
    expect(screen.queryByText(/neviens audzēknis to neredzēs/)).toBeNull();
  });

  it("ticks the course's groups even when the group list arrives after the course", async () => {
    setRoles("instructor");
    state.course = course({ group_ids: ["g-2"] });
    const get = auth.get.getMockImplementation()!;
    auth.get.mockImplementation(async (path: string) => {
      if (path === "/v1/groups") await new Promise((resolve) => setTimeout(resolve, 80));
      return get(path);
    });
    await open();
    const box = (await screen.findByLabelText("Grupa Bravo")) as HTMLInputElement;
    expect(box.checked).toBe(true);
    expect((screen.getByLabelText("Grupa Alfa") as HTMLInputElement).checked).toBe(false);
  });

  it("shows the owner the assigned groups and offers no save: core lets only instructors write a course", async () => {
    state.course = course({ group_ids: ["g-1"] });
    state.groups = [];
    await open();
    expect(screen.getByText("g-1")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Saglabāt grupas" })).toBeNull();
  });

  it("says saving drops groups the instructor does not instruct", async () => {
    setRoles("instructor");
    state.course = course({ group_ids: ["g-1", "g-far"] });
    await open();
    expect(screen.getByText(/Grupas, kuras jūs nevadāt: g-far/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Saglabāt grupas" }));
    await waitFor(() => expect(auth.patch).toHaveBeenCalledWith(`/v1/courses/${COURSE}`, { group_ids: ["g-1"] }));
  });

  it("DOC-06 warns when a ticked group is outside a module's document audience", async () => {
    setRoles("instructor");
    state.audiences = { "d-1": ["g-1"], "d-2": [] };
    await open();
    await userEvent.click(screen.getByLabelText("Grupa Alfa"));
    expect(screen.queryByRole("list", { name: "Dokumenti ārpus kursa grupām" })).toBeNull();
    await userEvent.click(screen.getByLabelText("Grupa Bravo"));
    const warnings = await screen.findByRole("list", { name: "Dokumenti ārpus kursa grupām" });
    expect(within(warnings).getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "1. modulis “Pirmais modulis”: tā dokuments nav pieejams grupām Grupa Bravo. Šo grupu dalībnieki neredzēs slaidus, kamēr dokumenta auditorija tās neietvers.",
    ]);
    // The warning informs; saving still works.
    await userEvent.click(screen.getByRole("button", { name: "Saglabāt grupas" }));
    await waitFor(() => expect(auth.patch).toHaveBeenCalledWith(`/v1/courses/${COURSE}`, { group_ids: ["g-1", "g-2"] }));
  });

  it("DOC-06 says when a module's document cannot be checked", async () => {
    setRoles("instructor");
    state.audiences = { "d-1": [] };
    state.course = course({ group_ids: ["g-1"] });
    await open();
    const warnings = await screen.findByRole("list", { name: "Dokumenti ārpus kursa grupām" });
    expect(within(warnings).getByText(/2\. modulis “Otrais modulis”: jūs neredzat tā dokumentu/)).toBeTruthy();
  });

  it("DOC-06 does not ask the document service for the owner, who assigns no groups", async () => {
    state.course = course({ group_ids: ["g-1"] });
    await open();
    expect(auth.knowledge).not.toHaveBeenCalled();
  });
});

// SEC-19, #305: core lets only the course's owner or a content owner change it; the page offers
// no control that core would refuse.
describe("ownership", () => {
  const EDITS = ["Pieprasīt publicēšanu", "Saglabāt grupas", "Sagatavot jautājumu melnrakstus", "Rakstīt jautājumu"];

  afterEach(() => {
    auth.user = undefined;
  });

  it("gives an instructor who does not own the course no edit control, and says why", async () => {
    setRoles("instructor");
    auth.user = { sub: "zs-me", roles: ["instructor"], clearance: "internal" };
    state.course = course({ owner_id: "zs-other" });
    state.questions[MODULE_2] = [question(4, MODULE_2, "approved")];
    await open();
    expect(screen.getByText(/Šo kursu maina tikai tam piešķirtais instruktors/)).toBeTruthy();
    for (const name of EDITS) expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.queryByRole("button", { name: /Labot/ })).toBeNull();
  });

  it("gives the instructor who owns the course every edit control", async () => {
    setRoles("instructor");
    auth.user = { sub: "zs-me", roles: ["instructor"], clearance: "internal" };
    state.course = course({ owner_id: "zs-me" });
    state.questions[MODULE_2] = [question(4, MODULE_2, "approved")];
    await open();
    expect(screen.queryByText(/Šo kursu maina tikai tam piešķirtais instruktors/)).toBeNull();
    expect(screen.getByRole("button", { name: "Pieprasīt publicēšanu" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Saglabāt grupas" })).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Rakstīt jautājumu" }).length).toBe(2);
  });

  it("lets a content owner author questions on any course", async () => {
    auth.user = { sub: "zs-owner", roles: ["content_owner"], clearance: "restricted" };
    state.course = course({ owner_id: "zs-other" });
    await open();
    expect(screen.queryByText(/Šo kursu maina tikai tam piešķirtais instruktors/)).toBeNull();
    expect(screen.getAllByRole("button", { name: "Rakstīt jautājumu" }).length).toBe(2);
  });
});

describe("page", () => {
  it("answers in English too", async () => {
    await i18n.changeLanguage("en");
    render(
      <MemoryRouter initialEntries={[`/admin/courses/${COURSE}`]}>
        <Routes>
          <Route path="/admin/courses/:courseId" element={<CourseAdminDetailPage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByRole("heading", { level: 1, name: "Sample course" })).toBeTruthy();
    expect(await screen.findByText("Approved: 1")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Draft questions" }).length).toBe(2);
    expect(screen.getByText(/Cannot publish\. This module has no approved question yet/)).toBeTruthy();
  });

  it("is open to the content owner and instructors, and to no learner or administrator", () => {
    const route = routes.find((r) => r.path === "/admin/courses/:courseId")!;
    expect(visibleTo(route, ["content_owner"])).toBe(true);
    expect(visibleTo(route, ["instructor"])).toBe(true);
    expect(visibleTo(route, ["learner"])).toBe(false);
    expect(visibleTo(route, ["admin"])).toBe(false);
    expect(routes.find((r) => r.path === "/admin/courses")?.desk).toBe(true);
  });

  it("says when the course is gone", async () => {
    auth.get.mockImplementation(async (path: string) => {
      if (path === "/v1/groups") return [];
      throw new ApiError(404, "not found");
    });
    render(
      <MemoryRouter initialEntries={[`/admin/courses/${COURSE}`]}>
        <Routes>
          <Route path="/admin/courses/:courseId" element={<CourseAdminDetailPage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect((await screen.findByRole("alert")).textContent).toMatch(/Šāda kursa nav/);
  });
});
