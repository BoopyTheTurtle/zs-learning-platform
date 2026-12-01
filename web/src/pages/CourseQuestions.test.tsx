// An instructor writes and edits the questions of a course and sets a module test (#237), on the
// course admin page against a faked core. A hand-written question lands as a draft (CNT-01,
// CNT-03) in one of the three types (LRN-12); approval stays with the content owner (CNT-02).
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import { ApiError } from "../auth/api";
import type { Role } from "../auth/types";
import type { Question } from "../questions/types";
import CourseAdminDetailPage from "./CourseAdminDetailPage";

const COURSE = "c0000000-0000-4000-8000-000000000001";
const MODULE = "a0000000-0000-4000-8000-000000000001";
const DOC = "d0000000-0000-4000-8000-000000000001";
const VERSION = "b0000000-0000-4000-8000-000000000001";
const TEST = "e0000000-0000-4000-8000-000000000001";

const auth = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  put: vi.fn(),
  del: vi.fn(),
  knowledge: vi.fn(),
  hasRole: vi.fn(),
}));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../knowledge/PageViewer", () => ({
  default: ({ versionId, page }: { versionId: string; page: number }) => <div data-testid="viewer">{`${versionId}#${page}`}</div>,
}));

function question(n: number, over: Partial<Question> = {}): Question {
  return {
    id: `q-${n}`,
    module_id: MODULE,
    version: 1,
    status: "draft",
    origin: "ai",
    proposal_id: `p-${n}`,
    type: "single",
    critical: false,
    tier: "CLS",
    text: { lv: `Jautājums ${n}` },
    explanation: { lv: `Paskaidrojums ${n}` },
    options: [
      { id: "a", text: { lv: "Pirmais variants" }, correct: true },
      { id: "b", text: { lv: "Otrais variants" }, correct: false },
    ],
    source: { document_id: DOC, version_id: VERSION, page: 2 },
    topics: [],
    created_by: "service:drafter",
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-01T10:00:00Z",
    ...over,
  };
}

let state: { questions: Question[]; status: "draft" | "published"; test: { pass_mark_percent: number; max_attempts: number | null } };

function setRoles(...roles: Role[]) {
  auth.hasRole.mockImplementation((...wanted: Role[]) => wanted.some((r) => roles.includes(r)));
}

beforeEach(() => {
  setRoles("instructor");
  state = { questions: [question(1), question(2, { status: "approved", proposal_id: null })], status: "draft", test: { pass_mark_percent: 80, max_attempts: null } };
  auth.get.mockImplementation(async (path: string) => {
    if (path === `/v1/courses/${COURSE}`) {
      return {
        id: COURSE,
        title: { lv: "Sardzes kurss", en: "" },
        safety_critical: false,
        medical_review: "not_performed",
        status: state.status,
        group_ids: [],
        final_test_id: null,
        modules: [{ id: MODULE, course_id: COURSE, position: 1, title: { lv: "Sardzes pamati", en: "" }, outcomes: null, document_id: DOC, version_id: VERSION, page_count: 12, test_id: TEST }],
      };
    }
    if (path === "/v1/groups") return [];
    if (path === `/v1/modules/${MODULE}/questions`) return [...state.questions];
    if (path === `/v1/modules/${MODULE}/test`) return { id: TEST, course_id: COURSE, kind: "module", module_id: MODULE, ...state.test, question_count: 1 };
    if (path.startsWith("/v1/proposals?")) return [];
    throw new ApiError(404, "not found");
  });
  auth.post.mockImplementation(async (path: string, body: Partial<Question>) => {
    if (path === `/v1/modules/${MODULE}/questions`) {
      const created = question(state.questions.length + 1, { ...body, origin: "human", status: "draft", created_by: "instructor1" } as Partial<Question>);
      state.questions = [...state.questions, created];
      return created;
    }
    throw new ApiError(404, "not found");
  });
  auth.patch.mockImplementation(async (path: string, body: Record<string, unknown>) => {
    const asked = path.match(/^\/v1\/questions\/(.+)$/);
    if (asked) {
      const before = state.questions.find((q) => q.id === asked[1])!;
      const after = { ...before, ...body, status: "draft", version: before.status === "approved" ? before.version + 1 : before.version, proposal_id: before.proposal_id ?? "p-new" } as Question;
      state.questions = state.questions.map((q) => (q.id === after.id ? after : q));
      return after;
    }
    if (path === `/v1/tests/${TEST}`) {
      state.test = { ...state.test, ...(body as typeof state.test) };
      return { id: TEST, course_id: COURSE, kind: "module", module_id: MODULE, ...state.test, question_count: 1 };
    }
    throw new ApiError(404, "not found");
  });
  auth.del.mockImplementation(async (path: string) => {
    state.questions = state.questions.filter((q) => `/v1/questions/${q.id}` !== path);
  });
  // The groups panel reads the documents' audiences (DOC-06); every document is open here.
  auth.knowledge.mockImplementation(async (path: string) =>
    path === "/v1/documents" ? [] : { version_id: VERSION, document_id: DOC, document_title: "Sardzes dienesta pamati", page_count: 12, pdf_url: "", pages: [] },
  );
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
  await screen.findByRole("heading", { level: 1, name: "Sardzes kurss" });
  await screen.findByText(/^Apstiprināti: \d+$/);
  return screen.getByRole("region", { name: /1\. modulis: Sardzes pamati/ });
}

/** Open one question of the module's list and return its detail. */
async function openQuestion(card: HTMLElement, user: ReturnType<typeof userEvent.setup>, text: string) {
  await user.click(within(card).getByText(/Moduļa jautājumi \(\d+\)/));
  const item = within(card).getByText(text).closest("li")!;
  await user.click(within(item).getByRole("button", { name: "Atvērt" }));
  return within(card).findByRole("region", { name: "Jautājums" });
}

describe("an instructor reads and edits the questions of a course (CNT-03)", () => {
  it("CNT-03 opens a question with its answers and source page, and offers no approval", async () => {
    const user = userEvent.setup();
    const detail = await openQuestion(await open(), user, "Jautājums 1");
    expect(within(detail).getByRole("heading", { name: "Jautājums 1" })).toBeTruthy();
    expect(within(detail).getByText("Pirmais variants")).toBeTruthy();
    expect(within(detail).getByText("Paskaidrojums 1")).toBeTruthy();
    expect(await within(detail).findByText("Avots: Sardzes dienesta pamati, 2. lpp.")).toBeTruthy();
    expect(screen.getByTestId("viewer").textContent).toBe(`${VERSION}#2`);
    expect(within(detail).queryByRole("button", { name: "Apstiprināt" })).toBeNull();
    expect(within(detail).getByText(/apstiprina satura atbildīgā persona/)).toBeTruthy();
  });

  it("CNT-01 CNT-03 saves an edit of a draft with PATCH and keeps it a draft", async () => {
    const user = userEvent.setup();
    const card = await open();
    const detail = await openQuestion(card, user, "Jautājums 1");
    await user.click(within(detail).getByRole("button", { name: "Labot" }));
    const text = within(detail).getByLabelText("Jautājuma teksts");
    await user.clear(text);
    await user.type(text, "Kam sargs ziņo?");
    await user.click(within(detail).getByRole("button", { name: "Saglabāt" }));

    await waitFor(() => expect(auth.patch).toHaveBeenCalledTimes(1));
    const [path, body] = auth.patch.mock.calls[0];
    expect(path).toBe("/v1/questions/q-1");
    expect(body.text).toEqual({ lv: "Kam sargs ziņo?" });
    expect(body).not.toHaveProperty("status");
    expect(await within(card).findByText(/Labojums saglabāts. Jautājums ir melnraksts/)).toBeTruthy();
    expect(await within(card).findByRole("heading", { name: "Kam sargs ziņo?" })).toBeTruthy();
  });

  it("CNT-03 warns that editing an approved question returns it to the drafts, and the counts follow", async () => {
    const user = userEvent.setup();
    const card = await open();
    expect(within(card).getByText("Apstiprināti: 1")).toBeTruthy();
    const detail = await openQuestion(card, user, "Jautājums 2");
    expect(within(detail).getByText(/Pēc labojuma tas atgriežas melnrakstos/)).toBeTruthy();
    expect(within(detail).queryByRole("button", { name: "Atmest" })).toBeNull();
    await user.click(within(detail).getByRole("button", { name: "Labot" }));
    await user.click(within(detail).getByRole("button", { name: "Saglabāt" }));
    expect(await within(card).findByText("Apstiprināti: 0")).toBeTruthy();
    expect(within(card).getByText("Melnraksti: 2")).toBeTruthy();
  });

  it("CNT-03 discards a draft after a confirmation, and says why a used one stays", async () => {
    const user = userEvent.setup();
    const card = await open();
    let detail = await openQuestion(card, user, "Jautājums 1");
    await user.click(within(detail).getByRole("button", { name: "Atmest" }));
    expect(auth.del).not.toHaveBeenCalled();
    auth.del.mockRejectedValueOnce(new ApiError(409, "Conflict", { code: "question_in_use", detail: "withdraw this question instead of deleting it" }));
    await user.click(within(detail).getByRole("button", { name: "Jā, atmest" }));
    expect((await within(detail).findByRole("alert")).textContent).toMatch(/nevar atmest, jo tas ir lietots/);

    // The confirmation stays open after the refusal; the second try goes through.
    detail = within(card).getByRole("region", { name: "Jautājums" });
    await user.click(within(detail).getByRole("button", { name: "Jā, atmest" }));
    expect(await within(card).findByText("Melnraksts atmests.")).toBeTruthy();
    expect(auth.del).toHaveBeenLastCalledWith("/v1/questions/q-1");
    expect(within(card).queryByText("Jautājums 1")).toBeNull();
    expect(within(card).getByText(/Moduļa jautājumi \(1\)/)).toBeTruthy();
  });

  it("CNT-03 keeps the edit form and names the reason when core refuses the edit", async () => {
    const user = userEvent.setup();
    const detail = await openQuestion(await open(), user, "Jautājums 1");
    await user.click(within(detail).getByRole("button", { name: "Labot" }));
    auth.patch.mockRejectedValueOnce(new ApiError(422, "Unprocessable", { detail: "the source page does not exist in the linked version" }));
    await user.click(within(detail).getByRole("button", { name: "Saglabāt" }));
    expect((await within(detail).findByRole("alert")).textContent).toMatch(/Jautājumu nevar saglabāt/);
    expect(within(detail).getByLabelText("Jautājuma teksts")).toBeTruthy();
  });
});

describe("an instructor writes a question by hand (CNT-01, LRN-12)", () => {
  /** Open the form on one type. A change of type starts the form afresh, so the type comes first. */
  async function startWriting(user: ReturnType<typeof userEvent.setup>, type = "single") {
    const card = await open();
    await user.click(within(card).getByRole("button", { name: "Rakstīt jautājumu" }));
    const first = await within(card).findByRole("form", { name: "Jauns jautājums" });
    if (type !== "single") await user.selectOptions(within(first).getByLabelText("Jautājuma veids"), type);
    return { card, form: await within(card).findByRole("form", { name: "Jauns jautājums" }) };
  }

  it("CNT-01 CNT-03 LRN-12 files a single-choice question as a draft with its source page", async () => {
    const user = userEvent.setup();
    const { card, form } = await startWriting(user);
    await user.type(within(form).getByLabelText("Jautājuma teksts"), "Kam sargs ziņo trauksmes gadījumā?");
    await user.type(within(form).getByLabelText("1. varianta teksts"), "Dežūrdaļai");
    await user.type(within(form).getByLabelText("2. varianta teksts"), "Nevienam");
    // The form starts with three empty options; this question has two.
    await user.click(within(form).getAllByRole("button", { name: "Noņemt" })[2]);
    await user.click(within(form).getByLabelText("1. variants ir pareizs"));
    await user.type(within(form).getByLabelText("Paskaidrojums"), "Sargs ziņo dežūrdaļai.");
    await user.clear(within(form).getByLabelText("Avota slaids (1–12)"));
    await user.type(within(form).getByLabelText("Avota slaids (1–12)"), "3");
    await user.selectOptions(within(form).getByLabelText("Līmenis (Blūma taksonomija)"), "2");
    await user.click(within(form).getByRole("button", { name: "Saglabāt melnrakstu" }));

    await waitFor(() => expect(auth.post).toHaveBeenCalledTimes(1));
    expect(auth.post).toHaveBeenCalledWith(`/v1/modules/${MODULE}/questions`, {
      type: "single",
      text: { lv: "Kam sargs ziņo trauksmes gadījumā?" },
      explanation: { lv: "Sargs ziņo dežūrdaļai." },
      options: [
        { text: { lv: "Dežūrdaļai" }, correct: true },
        { text: { lv: "Nevienam" }, correct: false },
      ],
      level: 2,
      source: { document_id: DOC, version_id: VERSION, page: 3 },
    });
    expect(await within(card).findByText(/Jautājums saglabāts kā melnraksts/)).toBeTruthy();
    expect(await within(card).findByText("Melnraksti: 2")).toBeTruthy();
    expect(within(card).queryByRole("form", { name: "Jauns jautājums" })).toBeNull();
  });

  it("LRN-12 files a multi-select question with every correct option marked", async () => {
    const user = userEvent.setup();
    const { form } = await startWriting(user, "multi");
    await user.type(within(form).getByLabelText("Jautājuma teksts"), "Ko sargs pārbauda?");
    await user.type(within(form).getByLabelText("1. varianta teksts"), "Inventāru");
    await user.type(within(form).getByLabelText("2. varianta teksts"), "Sakarus");
    await user.type(within(form).getByLabelText("3. varianta teksts"), "Ēdienkarti");
    await user.click(within(form).getByLabelText("1. variants ir pareizs"));
    await user.click(within(form).getByLabelText("2. variants ir pareizs"));
    await user.type(within(form).getByLabelText("Paskaidrojums"), "Sargs pārbauda inventāru un sakarus.");
    await user.click(within(form).getByRole("button", { name: "Saglabāt melnrakstu" }));

    await waitFor(() => expect(auth.post).toHaveBeenCalledTimes(1));
    const body = auth.post.mock.calls[0][1];
    expect(body.type).toBe("multi");
    expect(body.options.map((o: { correct: boolean }) => o.correct)).toEqual([true, true, false]);
    expect(body.source).toEqual({ document_id: DOC, version_id: VERSION, page: 1 });
    expect(body).not.toHaveProperty("expected_points");
  });

  it("LRN-12 files a free-text question with its expected points and its grader", async () => {
    const user = userEvent.setup();
    const { form } = await startWriting(user, "free_text");
    await user.type(within(form).getByLabelText("Jautājuma teksts"), "Aprakstiet posteņa pieņemšanu.");
    await user.type(within(form).getByLabelText("1. punkts"), "Pārbauda inventāru");
    await user.type(within(form).getByLabelText("Paskaidrojums"), "Posteni pieņem klātienē.");
    await user.click(within(form).getByRole("button", { name: "Saglabāt melnrakstu" }));

    await waitFor(() => expect(auth.post).toHaveBeenCalledTimes(1));
    const body = auth.post.mock.calls[0][1];
    expect(body).toMatchObject({ type: "free_text", expected_points: [{ lv: "Pārbauda inventāru" }], grader: "human" });
    expect(body).not.toHaveProperty("options");
  });

  it("CNT-03 asks for an explanation and a real slide before it calls core", async () => {
    const user = userEvent.setup();
    const { form } = await startWriting(user);
    await user.type(within(form).getByLabelText("Jautājuma teksts"), "Kam sargs ziņo?");
    await user.type(within(form).getByLabelText("1. varianta teksts"), "Dežūrdaļai");
    await user.type(within(form).getByLabelText("2. varianta teksts"), "Nevienam");
    await user.type(within(form).getByLabelText("3. varianta teksts"), "Kaimiņam");
    await user.click(within(form).getByLabelText("1. variants ir pareizs"));
    await user.click(within(form).getByRole("button", { name: "Saglabāt melnrakstu" }));
    expect((await within(form).findByRole("alert")).textContent).toMatch(/Ierakstiet paskaidrojumu/);
    await user.type(within(form).getByLabelText("Paskaidrojums"), "Sargs ziņo dežūrdaļai.");
    await user.clear(within(form).getByLabelText("Avota slaids (1–12)"));
    await user.type(within(form).getByLabelText("Avota slaids (1–12)"), "13");
    await user.click(within(form).getByRole("button", { name: "Saglabāt melnrakstu" }));
    expect((await within(form).findByRole("alert")).textContent).toMatch(/slaida numuru no 1 līdz 12/);
    expect(auth.post).not.toHaveBeenCalled();
  });

  it("CNT-01 keeps what was written and names the reason when core refuses the question", async () => {
    const user = userEvent.setup();
    const { form } = await startWriting(user, "free_text");
    await user.type(within(form).getByLabelText("Jautājuma teksts"), "Aprakstiet posteņa pieņemšanu.");
    await user.type(within(form).getByLabelText("1. punkts"), "Pārbauda inventāru");
    await user.type(within(form).getByLabelText("Paskaidrojums"), "Posteni pieņem klātienē.");
    auth.post.mockRejectedValueOnce(new ApiError(422, "Unprocessable", { detail: "the source must name the module's document and linked version" }));
    await user.click(within(form).getByRole("button", { name: "Saglabāt melnrakstu" }));
    expect((await within(form).findByRole("alert")).textContent).toMatch(/Jautājumu nevar saglabāt/);
    expect((within(form).getByLabelText("Jautājuma teksts") as HTMLTextAreaElement).value).toBe("Aprakstiet posteņa pieņemšanu.");
  });

  it("CNT-01 lets an instructor write on a published course: the draft still waits for the content owner", async () => {
    const user = userEvent.setup();
    state.status = "published";
    const card = await open();
    expect(within(card).getByRole("button", { name: "Rakstīt jautājumu" })).toBeTruthy();
    await user.click(within(card).getByRole("button", { name: "Rakstīt jautājumu" }));
    expect(await within(card).findByText(/Audzēkņi to redz tikai pēc satura atbildīgās personas apstiprinājuma/)).toBeTruthy();
  });
});

describe("an instructor sets a module test (CNT-01)", () => {
  async function settings(user: ReturnType<typeof userEvent.setup>) {
    const card = await open();
    await user.click(within(card).getByRole("button", { name: "Testa iestatījumi" }));
    return { card, form: await within(card).findByRole("form", { name: "Moduļa testa iestatījumi" }) };
  }

  it("CNT-01 shows the current pass mark and limit and saves both with PATCH /v1/tests/{id}", async () => {
    const user = userEvent.setup();
    const { card, form } = await settings(user);
    expect(auth.get).toHaveBeenCalledWith(`/v1/modules/${MODULE}/test`);
    const mark = within(form).getByLabelText("Nokārtošanas slieksnis (%)") as HTMLInputElement;
    expect(mark.value).toBe("80");
    const unlimited = within(form).getByLabelText("Mēģinājumu skaits nav ierobežots") as HTMLInputElement;
    expect(unlimited.checked).toBe(true);
    await user.clear(mark);
    await user.type(mark, "70");
    await user.click(unlimited);
    const limit = within(form).getByLabelText("Mēģinājumu skaits");
    await user.clear(limit);
    await user.type(limit, "3");
    await user.click(within(form).getByRole("button", { name: "Saglabāt testa iestatījumus" }));

    await waitFor(() => expect(auth.patch).toHaveBeenCalledWith(`/v1/tests/${TEST}`, { pass_mark_percent: 70, max_attempts: 3 }));
    expect(await within(card).findByText("Testa iestatījumi saglabāti.")).toBeTruthy();
    expect(within(card).getByText("Nokārtošanas slieksnis: 70%. Mēģinājumi: 3.")).toBeTruthy();
  });

  it("CNT-01 lifts the limit with max_attempts null", async () => {
    const user = userEvent.setup();
    state.test = { pass_mark_percent: 80, max_attempts: 2 };
    const { form } = await settings(user);
    await user.click(within(form).getByLabelText("Mēģinājumu skaits nav ierobežots"));
    await user.click(within(form).getByRole("button", { name: "Saglabāt testa iestatījumus" }));
    await waitFor(() => expect(auth.patch).toHaveBeenCalledWith(`/v1/tests/${TEST}`, { pass_mark_percent: 80, max_attempts: null }));
  });

  it("CNT-01 refuses a pass mark outside 1 to 100 and a limit below 1 before it calls core", async () => {
    const user = userEvent.setup();
    state.test = { pass_mark_percent: 80, max_attempts: 2 };
    const { form } = await settings(user);
    const mark = within(form).getByLabelText("Nokārtošanas slieksnis (%)");
    await user.clear(mark);
    await user.type(mark, "101");
    await user.click(within(form).getByRole("button", { name: "Saglabāt testa iestatījumus" }));
    expect((await within(form).findByRole("alert")).textContent).toMatch(/no 1 līdz 100/);
    await user.clear(mark);
    await user.type(mark, "80");
    const limit = within(form).getByLabelText("Mēģinājumu skaits");
    await user.clear(limit);
    await user.type(limit, "0");
    await user.click(within(form).getByRole("button", { name: "Saglabāt testa iestatījumus" }));
    expect((await within(form).findByRole("alert")).textContent).toMatch(/vismaz 1/);
    expect(auth.patch).not.toHaveBeenCalled();
  });

  it("CNT-01 offers another try when the settings fail to load, and names core's refusal on save", async () => {
    const user = userEvent.setup();
    const card = await open();
    const real = auth.get.getMockImplementation()!;
    auth.get.mockImplementation(async (path: string) => {
      if (path === `/v1/modules/${MODULE}/test`) throw new ApiError(500, "boom");
      return real(path);
    });
    await user.click(within(card).getByRole("button", { name: "Testa iestatījumi" }));
    expect((await within(card).findByRole("alert")).textContent).toMatch(/Testa iestatījumus neizdevās ielādēt/);
    auth.get.mockImplementation(real);
    await user.click(within(card).getByRole("button", { name: "Mēģināt vēlreiz" }));
    const form = await within(card).findByRole("form", { name: "Moduļa testa iestatījumi" });
    auth.patch.mockRejectedValueOnce(new ApiError(403, "Forbidden", { detail: "role not permitted" }));
    await user.click(within(form).getByRole("button", { name: "Saglabāt testa iestatījumus" }));
    expect((await within(form).findByRole("alert")).textContent).toMatch(/nav tiesību/);
  });

  it("CNT-01 shows the test settings to an instructor only: core lets no one else set a module test", async () => {
    setRoles("content_owner");
    const card = await open();
    expect(within(card).queryByRole("button", { name: "Testa iestatījumi" })).toBeNull();
    // A content owner may write and edit questions (core allows both roles); the queue approves.
    expect(within(card).getByRole("button", { name: "Rakstīt jautājumu" })).toBeTruthy();
  });
});
