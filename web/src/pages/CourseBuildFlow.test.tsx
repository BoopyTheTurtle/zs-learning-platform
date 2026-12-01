// An instructor builds a course in the app (CNT-01, #236): upload result, new course, a module
// from the document, outcomes, question drafts, and the publication request, against a faked core
// and a faked document service. The pages must call the existing routes and leave no dead end.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import { ApiError } from "../auth/api";
import type { Role } from "../auth/types";
import type { Module } from "../courses/types";
import type { Question } from "../questions/types";
import CourseAdminDetailPage from "./CourseAdminDetailPage";
import CourseAdminPage from "./CourseAdminPage";
import UploadPage from "./UploadPage";

const auth = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  put: vi.fn(),
  del: vi.fn(),
  knowledge: vi.fn(),
  hasRole: vi.fn(),
  user: { sub: "instructor1", roles: ["instructor"], clearance: "internal" },
}));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../knowledge/PageViewer", () => ({ default: () => <div data-testid="viewer" /> }));

const DOC = "d0000000-0000-4000-8000-000000000001";
const VERSION = "b0000000-0000-4000-8000-000000000001";
const COURSE = "c0000000-0000-4000-8000-000000000009";

function version(status = "published") {
  return { id: VERSION, document_id: DOC, version_number: 1, status, filename: "sardze.pptx", format: "pptx", size_bytes: 2048, page_count: 12, chunk_count: 9 };
}
function doc(id = DOC, title = "Sardzes dienesta pamati", status = "published") {
  return { id, title, classification: "public", language: "lv", version_count: 1, latest_version: { ...version(status), document_id: id } };
}

function question(n: number, moduleId: string, status: "draft" | "approved"): Question {
  return {
    id: `q-${n}`,
    module_id: moduleId,
    version: 1,
    status,
    origin: "ai",
    type: "single",
    critical: false,
    tier: "CLS",
    text: { lv: `Jautājums ${n}` },
    explanation: { lv: "Paskaidrojums" },
    source: { document_id: DOC, version_id: VERSION, page: 1 },
    topics: [],
    created_by: "service:drafter",
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-01T10:00:00Z",
  };
}

interface FakeCourse {
  id: string;
  title: { lv: string; en: string };
  description: { lv: string; en: string } | null;
  safety_critical: boolean;
  medical_review: string;
  status: "draft" | "published";
  group_ids: string[];
  modules: Module[];
  final_test_id: null;
}

let state: { courses: FakeCourse[]; questions: Record<string, Question[]>; docs: ReturnType<typeof doc>[]; proposals: unknown[]; job?: Record<string, unknown> };

function setRoles(...roles: Role[]) {
  auth.hasRole.mockImplementation((...wanted: Role[]) => wanted.some((r) => roles.includes(r)));
}

function courseOf(id: string): FakeCourse {
  const found = state.courses.find((c) => c.id === id);
  if (!found) throw new ApiError(404, "not found");
  return found;
}

function moduleOf(id: string): { course: FakeCourse; module: Module } {
  for (const course of state.courses) {
    const module = course.modules.find((m) => m.id === id);
    if (module) return { course, module };
  }
  throw new ApiError(404, "not found");
}

function renumber(course: FakeCourse) {
  course.modules = course.modules.map((m, i) => ({ ...m, position: i + 1 }));
}

/** The fake core: the routes of contracts/core.openapi.yaml that course building uses. */
function installCore() {
  auth.get.mockImplementation(async (path: string) => {
    if (path === "/v1/catalog/courses") {
      return state.courses.map((c) => ({ id: c.id, title: c.title, safety_critical: c.safety_critical, status: c.status, module_count: c.modules.length, group_ids: c.group_ids, updated_at: "2026-12-01T10:00:00Z" }));
    }
    if (path === "/v1/groups") return [];
    const one = path.match(/^\/v1\/courses\/([^/]+)$/);
    if (one) return { ...courseOf(one[1]) };
    const asked = path.match(/^\/v1\/modules\/([^/]+)\/questions$/);
    if (asked) return state.questions[asked[1]] ?? [];
    if (path.startsWith("/v1/proposals?")) return state.proposals;
    if (state.job && (path === "/v1/drafting-jobs/j-1" || path.endsWith("/drafting-job"))) return state.job;
    throw new ApiError(404, "not found");
  });
  auth.post.mockImplementation(async (path: string, body?: Record<string, unknown>) => {
    if (path === "/v1/courses") {
      const created: FakeCourse = {
        id: COURSE,
        title: body!.title as FakeCourse["title"],
        description: (body!.description as FakeCourse["description"]) ?? null,
        safety_critical: body!.safety_critical as boolean,
        medical_review: "not_performed",
        status: "draft",
        group_ids: body!.group_ids as string[],
        modules: [],
        final_test_id: null,
      };
      state.courses.push(created);
      return created;
    }
    const add = path.match(/^\/v1\/courses\/([^/]+)\/modules$/);
    if (add) {
      const course = courseOf(add[1]);
      const n = course.modules.length + 1;
      const module: Module = {
        id: `m-${n}`,
        course_id: course.id,
        position: n,
        title: body!.title as Module["title"],
        outcomes: (body!.outcomes as string | undefined) ?? null,
        document_id: body!.document_id as string,
        version_id: VERSION,
        page_count: 12,
        test_id: `t-${n}`,
      };
      course.modules = [...course.modules, module];
      return module;
    }
    const drafts = path.match(/^\/v1\/modules\/([^/]+)\/question-drafts$/);
    if (drafts) {
      state.questions[drafts[1]] = [question(1, drafts[1], "draft"), question(2, drafts[1], "draft")];
      const result = { proposals: [{ id: "p-1" }, { id: "p-2" }], rejected: [], generation: { model: "sample-model", provider: "sample-provider", locality: "local" } };
      state.job = { id: "j-1", module_id: drafts[1], kind: "questions", status: "done", request: null, requested_by: "u-1", progress: null, result, error: null };
      return { ...state.job, status: "queued", result: null };
    }
    if (path === "/v1/proposals") {
      const proposal = { id: "p-pub", kind: "course_publication", status: "draft", course_id: body!.course_id };
      state.proposals.push(proposal);
      return proposal;
    }
    throw new ApiError(404, "not found");
  });
  auth.patch.mockImplementation(async (path: string, body: Record<string, unknown>) => {
    const found = path.match(/^\/v1\/modules\/([^/]+)$/);
    if (!found) throw new ApiError(404, "not found");
    const { course, module } = moduleOf(found[1]);
    const edited = { ...module, ...body, outcomes: ((body.outcomes as string | undefined) ?? module.outcomes ?? "").trim() || null } as Module;
    course.modules = course.modules.map((m) => (m.id === module.id ? edited : m));
    return edited;
  });
  auth.put.mockImplementation(async (path: string, body: { module_ids: string[] }) => {
    const found = path.match(/^\/v1\/courses\/([^/]+)\/modules\/order$/);
    if (!found) throw new ApiError(404, "not found");
    const course = courseOf(found[1]);
    course.modules = body.module_ids.map((id) => course.modules.find((m) => m.id === id)!);
    renumber(course);
    return course.modules;
  });
  auth.del.mockImplementation(async (path: string) => {
    const found = path.match(/^\/v1\/modules\/([^/]+)$/);
    if (!found) throw new ApiError(404, "not found");
    const { course, module } = moduleOf(found[1]);
    course.modules = course.modules.filter((m) => m.id !== module.id);
    renumber(course);
  });
  auth.knowledge.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path === "/v1/documents" && init?.method === "POST") {
      state.docs.push(doc());
      return { document: doc(), version: version() };
    }
    if (path === "/v1/documents") return state.docs;
    throw new ApiError(404, "not found");
  });
}

function seedCourse(titles: string[], over: Partial<FakeCourse> = {}) {
  const modules = titles.map((title, i) => ({
    id: `m-${i + 1}`,
    course_id: COURSE,
    position: i + 1,
    title: { lv: title, en: "" },
    outcomes: null,
    document_id: DOC,
    version_id: VERSION,
    page_count: 12,
    test_id: `t-${i + 1}`,
  }));
  state.courses.push({ id: COURSE, title: { lv: "Sardzes kurss", en: "" }, description: null, safety_critical: false, medical_review: "not_performed", status: "draft", group_ids: [], modules, final_test_id: null, ...over });
}

beforeEach(() => {
  setRoles("instructor");
  state = { courses: [], questions: {}, docs: [], proposals: [] };
  installCore();
});

afterEach(async () => {
  cleanup();
  vi.clearAllMocks();
  await i18n.changeLanguage("lv");
});

function app(at: string) {
  render(
    <MemoryRouter initialEntries={[at]}>
      <Routes>
        <Route path="/documents/upload" element={<UploadPage />} />
        <Route path="/documents" element={<p>Dokumentu saraksts</p>} />
        <Route path="/admin/courses" element={<CourseAdminPage />} />
        <Route path="/admin/courses/:courseId" element={<CourseAdminDetailPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

/**
 * Fill and send the real upload form. jsdom's FormData does not see the files user-event sets on
 * an input, so the form's file comes from a patched `get`; everything else is the form's own.
 */
async function upload(user: ReturnType<typeof userEvent.setup>) {
  const file = new File(["slides"], "sardze.pptx");
  const original = FormData.prototype.get;
  vi.spyOn(FormData.prototype, "get").mockImplementation(function (this: FormData, name: string) {
    return name === "file" ? file : original.call(this, name);
  });
  await user.type(screen.getByLabelText("Nosaukums"), "Sardzes dienesta pamati");
  await user.upload(screen.getByLabelText(/^Datne/), file);
  await user.selectOptions(screen.getByLabelText("Informācijas klasifikācija"), "public");
  await user.click(screen.getByRole("button", { name: "Augšupielādēt" }));
}

/** The form the upload sent to the document service, once it has. */
function posted(): FormData | undefined {
  const call = auth.knowledge.mock.calls.find(([path, init]) => path === "/v1/documents" && (init as RequestInit | undefined)?.method === "POST");
  return call ? ((call[1] as RequestInit).body as FormData) : undefined;
}

async function openCourse(query = "") {
  app(`/admin/courses/${COURSE}${query}`);
  await screen.findByRole("heading", { level: 1, name: "Sardzes kurss" });
}

function card(name: RegExp) {
  return screen.getByRole("region", { name });
}

describe("an instructor builds a course from an uploaded document (CNT-01)", () => {
  it("CNT-01 walks from the upload result to the publication request", async () => {
    const user = userEvent.setup();
    app("/documents/upload");

    // 1. Upload: the result offers a course from the new document.
    await upload(user);
    await user.click(await screen.findByRole("link", { name: "Izveidot kursu no šī dokumenta" }));

    // 2. New course: the form calls POST /v1/courses and opens the course.
    await screen.findByRole("heading", { name: "Jauns kurss" });
    await user.type(screen.getByLabelText("Kursa nosaukums latviski"), "Sardzes kurss");
    await user.click(screen.getByRole("button", { name: "Izveidot kursu" }));
    await screen.findByRole("heading", { level: 1, name: "Sardzes kurss" });
    expect(auth.post).toHaveBeenCalledWith("/v1/courses", { title: { lv: "Sardzes kurss", en: "" }, safety_critical: false, group_ids: [] });

    // 3. Add a module: the picker opens with the uploaded document chosen and its title offered.
    const picker = await screen.findByRole("form", { name: "Pievienot moduli" });
    await waitFor(() => expect((within(picker).getByLabelText("Dokuments") as HTMLSelectElement).value).toBe(DOC));
    expect((within(picker).getByLabelText("Moduļa nosaukums latviski") as HTMLInputElement).value).toBe("Sardzes dienesta pamati");
    await user.type(within(picker).getByLabelText(/^Sasniedzamie rezultāti/), "Zina posteņa pieņemšanas kārtību.");
    await user.click(within(picker).getByRole("button", { name: "Pievienot moduli" }));
    const module = await screen.findByRole("region", { name: /1\. modulis: Sardzes dienesta pamati/ });
    expect(auth.post).toHaveBeenCalledWith(`/v1/courses/${COURSE}/modules`, {
      title: { lv: "Sardzes dienesta pamati", en: "" },
      outcomes: "Zina posteņa pieņemšanas kārtību.",
      document_id: DOC,
    });
    expect(within(module).getByText("Zina posteņa pieņemšanas kārtību.")).toBeTruthy();

    // 4. Outcomes: the card edits them with PATCH /v1/modules/{id}.
    await user.click(within(module).getByRole("button", { name: "Labot moduli" }));
    const outcomes = within(module).getByLabelText(/^Sasniedzamie rezultāti/);
    await user.clear(outcomes);
    await user.type(outcomes, "Prot pieņemt un nodot posteni.");
    await user.click(within(module).getByRole("button", { name: "Saglabāt moduli" }));
    await within(module).findByText("Prot pieņemt un nodot posteni.");
    expect(auth.patch).toHaveBeenCalledWith("/v1/modules/m-1", { title: { lv: "Sardzes dienesta pamati", en: "" }, outcomes: "Prot pieņemt un nodot posteni." });

    // 5. Drafts: the AI files drafts; publication stays blocked until a human approves one.
    await user.click(within(module).getByRole("button", { name: "Sagatavot jautājumu melnrakstus" }));
    await within(module).findByText("Melnraksti: 2");
    expect((screen.getByRole("button", { name: "Pieprasīt publicēšanu" }) as HTMLButtonElement).disabled).toBe(true);

    // 6. The content owner approves a question in the queue; the instructor comes back and asks.
    cleanup();
    state.questions["m-1"] = [question(1, "m-1", "approved"), question(2, "m-1", "draft")];
    await openCourse();
    await screen.findByText("Apstiprināti: 1");
    await user.click(screen.getByRole("button", { name: "Pieprasīt publicēšanu" }));
    expect(await screen.findByText(/Publicēšana pieprasīta/)).toBeTruthy();
    expect(auth.post).toHaveBeenCalledWith("/v1/proposals", { kind: "course_publication", course_id: COURSE });
  });

  it("DOC-10 shows the coverage of the new version in the upload result", async () => {
    const user = userEvent.setup();
    const original = auth.knowledge.getMockImplementation()!;
    auth.knowledge.mockImplementation(async (path: string, init?: RequestInit) => {
      const result = (await original(path, init)) as { version?: object };
      if (path === "/v1/documents" && init?.method === "POST") {
        const coverage = { sections: 9, chars_extracted: 4000, chars_indexed: 4000, empty_pages: [4], warnings: ["empty_pages"] };
        return { ...result, version: { ...result.version, coverage } };
      }
      return result;
    });
    app("/documents/upload");
    await upload(user);
    expect(await screen.findByText(/atrastas 9 sadaļas/)).toBeTruthy();
    expect((await screen.findByRole("alert")).textContent).toMatch(/1 lapa bez teksta \(lapa 4\)/);
  });

  it("DOC-06 sends the ticked groups as the new document's audience", async () => {
    const user = userEvent.setup();
    const core = auth.get.getMockImplementation()!;
    auth.get.mockImplementation(async (path: string) =>
      path === "/v1/groups" ? [{ id: "g-1", label: "Grupa Alfa", member_role: "instructor" }] : core(path),
    );
    app("/documents/upload");
    await user.click(await screen.findByLabelText("Grupa Alfa"));
    await upload(user);
    await waitFor(() => expect(posted()).toBeDefined());
    expect(posted()!.getAll("audience")).toEqual(["g-1"]);
  });

  it("DOC-06 uploads a document open to everyone when no group is ticked", async () => {
    const user = userEvent.setup();
    app("/documents/upload");
    expect(await screen.findByText(/Nav grupu, no kurām izvēlēties/)).toBeTruthy();
    await upload(user);
    await waitFor(() => expect(posted()).toBeDefined());
    expect(posted()!.getAll("audience")).toEqual([]);
  });

  it("CNT-01 offers a module in an existing course after an upload", async () => {
    const user = userEvent.setup();
    seedCourse([]);
    app("/documents/upload");
    await upload(user);
    await user.click(await screen.findByRole("link", { name: "Pievienot kā moduli esošam kursam" }));

    expect(await screen.findByText(/Izvēlieties kursu, kuram pievienot moduli/)).toBeTruthy();
    await user.click(await screen.findByRole("link", { name: "Sardzes kurss" }));
    const picker = await screen.findByRole("form", { name: "Pievienot moduli" });
    await waitFor(() => expect((within(picker).getByLabelText("Dokuments") as HTMLSelectElement).value).toBe(DOC));
  });

  it("CNT-01 keeps the form and names the reason when core refuses a new course", async () => {
    const user = userEvent.setup();
    auth.post.mockRejectedValueOnce(new ApiError(403, "Forbidden", { detail: "role not permitted" }));
    app("/admin/courses?new=1");
    await user.type(await screen.findByLabelText("Kursa nosaukums latviski"), "Sardzes kurss");
    await user.click(screen.getByRole("button", { name: "Izveidot kursu" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/nav tiesību/);
    expect((screen.getByLabelText("Kursa nosaukums latviski") as HTMLInputElement).value).toBe("Sardzes kurss");
  });

  it("CNT-01 asks for a Latvian title before it calls core", async () => {
    const user = userEvent.setup();
    app("/admin/courses?new=1");
    await user.click(await screen.findByRole("button", { name: "Izveidot kursu" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/Norādiet kursa nosaukumu/);
    expect(auth.post).not.toHaveBeenCalled();
  });

  it("CNT-01 shows the new course button to an instructor only: core lets no one else create", async () => {
    app("/admin/courses");
    expect(await screen.findByRole("link", { name: "Jauns kurss" })).toBeTruthy();
    cleanup();
    setRoles("content_owner");
    app("/admin/courses");
    await screen.findByText("Kursu vēl nav.");
    expect(screen.queryByRole("link", { name: "Jauns kurss" })).toBeNull();
  });
});

describe("the add-module picker (CNT-01)", () => {
  it("CNT-01 offers only documents with a current published version", async () => {
    const user = userEvent.setup();
    seedCourse([]);
    state.docs = [doc(), doc("d-2", "Atsaukts dokuments", "withdrawn")];
    await openCourse();
    await user.click(screen.getByRole("button", { name: "Pievienot moduli" }));
    const select = (await screen.findByLabelText("Dokuments")) as HTMLSelectElement;
    await waitFor(() => expect([...select.options].map((o) => o.textContent)).toContain("Sardzes dienesta pamati (1. versija)"));
    expect([...select.options].map((o) => o.textContent)).not.toContain("Atsaukts dokuments (1. versija)");
  });

  it("CNT-01 points to the upload page when no document can be linked", async () => {
    const user = userEvent.setup();
    seedCourse([]);
    await openCourse();
    await user.click(screen.getByRole("button", { name: "Pievienot moduli" }));
    expect(await screen.findByText(/Nav neviena publicēta dokumenta/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Augšupielādēt dokumentu" }).getAttribute("href")).toBe("/documents/upload");
  });

  it("CNT-01 offers another try when the document list fails to load", async () => {
    const user = userEvent.setup();
    seedCourse([]);
    auth.knowledge.mockRejectedValueOnce(new ApiError(503, "down"));
    await openCourse();
    await user.click(screen.getByRole("button", { name: "Pievienot moduli" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/Dokumentu sarakstu neizdevās ielādēt/);
    state.docs = [doc()];
    await user.click(screen.getByRole("button", { name: "Mēģināt vēlreiz" }));
    expect(await screen.findByLabelText("Dokuments")).toBeTruthy();
  });

  it("CNT-01 says so when the document has no current version any more", async () => {
    const user = userEvent.setup();
    seedCourse([]);
    state.docs = [doc()];
    await openCourse(`?document=${DOC}`);
    const picker = await screen.findByRole("form", { name: "Pievienot moduli" });
    await waitFor(() => expect((within(picker).getByLabelText("Dokuments") as HTMLSelectElement).value).toBe(DOC));
    auth.post.mockRejectedValueOnce(new ApiError(422, "Unprocessable", { code: "unknown_document", detail: "no such document, or no current approved version of it" }));
    await user.click(within(picker).getByRole("button", { name: "Pievienot moduli" }));
    expect((await within(picker).findByRole("alert")).textContent).toMatch(/Dokumentam nav spēkā esošas publicētas versijas/);
  });
});

describe("shaping the modules of an unpublished course (CNT-01)", () => {
  it("CNT-01 moves a module down with the whole order", async () => {
    const user = userEvent.setup();
    seedCourse(["Pirmais", "Otrais", "Trešais"]);
    await openCourse();
    const first = card(/1\. modulis: Pirmais/);
    expect((within(first).getByRole("button", { name: "Pārvietot augstāk" }) as HTMLButtonElement).disabled).toBe(true);
    await user.click(within(first).getByRole("button", { name: "Pārvietot zemāk" }));
    await screen.findByRole("region", { name: /2\. modulis: Pirmais/ });
    expect(auth.put).toHaveBeenCalledWith(`/v1/courses/${COURSE}/modules/order`, { module_ids: ["m-2", "m-1", "m-3"] });
    expect(screen.getByRole("region", { name: /1\. modulis: Otrais/ })).toBeTruthy();
  });

  it("CNT-01 removes a module after a confirmation", async () => {
    const user = userEvent.setup();
    seedCourse(["Pirmais", "Otrais"]);
    await openCourse();
    await user.click(within(card(/1\. modulis: Pirmais/)).getByRole("button", { name: "Noņemt moduli" }));
    expect(auth.del).not.toHaveBeenCalled();
    await user.click(within(card(/1\. modulis: Pirmais/)).getByRole("button", { name: "Jā, noņemt" }));
    await screen.findByRole("region", { name: /1\. modulis: Otrais/ });
    expect(auth.del).toHaveBeenCalledWith("/v1/modules/m-1");
    expect(screen.queryByRole("region", { name: /Pirmais/ })).toBeNull();
  });

  it("CNT-01 keeps a module a learner has attempted and says why", async () => {
    const user = userEvent.setup();
    seedCourse(["Pirmais"]);
    auth.del.mockRejectedValueOnce(new ApiError(409, "Conflict", { code: "has_attempts", detail: "a learner has attempted this module" }));
    await openCourse();
    await user.click(within(card(/1\. modulis/)).getByRole("button", { name: "Noņemt moduli" }));
    await user.click(within(card(/1\. modulis/)).getByRole("button", { name: "Jā, noņemt" }));
    expect((await within(card(/1\. modulis/)).findByRole("alert")).textContent).toMatch(/audzēknis jau ir kārtojis/);
  });

  it("CNT-01 caps the outcomes at 600 characters and asks for a title before it calls core", async () => {
    const user = userEvent.setup();
    seedCourse(["Pirmais"]);
    await openCourse();
    const module = card(/1\. modulis/);
    await user.click(within(module).getByRole("button", { name: "Labot moduli" }));
    const field = within(module).getByLabelText(/^Sasniedzamie rezultāti/) as HTMLTextAreaElement;
    expect(field.maxLength).toBe(600);
    await user.clear(within(module).getByLabelText("Moduļa nosaukums latviski"));
    await user.click(within(module).getByRole("button", { name: "Saglabāt moduli" }));
    expect((await within(module).findByRole("alert")).textContent).toMatch(/Norādiet moduļa nosaukumu/);
    expect(auth.patch).not.toHaveBeenCalled();
  });

  it("CNT-01 offers no module changes on a published course and says how to get them back", async () => {
    seedCourse(["Pirmais"], { status: "published" });
    await openCourse();
    expect(screen.queryByRole("button", { name: "Labot moduli" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Pievienot moduli" })).toBeNull();
    expect(screen.getByText(/Publicēta kursa moduļus mainīt nevar/)).toBeTruthy();
  });

  it("CNT-01 gives a content owner no module forms: core lets only an instructor write a course", async () => {
    setRoles("content_owner");
    seedCourse(["Pirmais"]);
    await openCourse();
    expect(screen.queryByRole("button", { name: "Labot moduli" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Pievienot moduli" })).toBeNull();
  });
});
