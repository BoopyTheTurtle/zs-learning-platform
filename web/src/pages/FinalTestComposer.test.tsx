// An instructor composes the course's final test on the course admin page (#238, LRN-09): so many
// random questions per module, or picked ones, through the existing routes. Core is faked.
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
const FINAL = "f0000000-0000-4000-8000-000000000001";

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
vi.mock("../knowledge/PageViewer", () => ({ default: () => <div data-testid="viewer" /> }));

function question(n: number, moduleId: string, status: "draft" | "approved"): Question {
  return {
    id: `q-${n}`,
    module_id: moduleId,
    version: 1,
    status,
    origin: "human",
    type: "single",
    critical: false,
    tier: "CLS",
    text: { lv: `Jautājums ${n}` },
    explanation: { lv: "Paskaidrojums" },
    source: { document_id: "d-1", version_id: "v-1", page: 1 },
    topics: [],
    created_by: "instructor1",
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-01T10:00:00Z",
  };
}

interface FakeTest {
  id: string;
  course_id: string;
  kind: "final";
  module_id: null;
  pass_mark_percent: number;
  max_attempts: number | null;
  composition: { mode: "pick"; question_ids: string[] } | { mode: "random_per_module"; per_module: { module_id: string; count: number }[] };
  question_count: number;
  unavailable_question_ids?: string[];
}

let state: { final: FakeTest | null; questions: Record<string, Question[]>; status: "draft" | "published" };

function fakeTest(over: Partial<FakeTest> = {}): FakeTest {
  return {
    id: FINAL,
    course_id: COURSE,
    kind: "final",
    module_id: null,
    pass_mark_percent: 80,
    max_attempts: 2,
    composition: { mode: "random_per_module", per_module: [{ module_id: "m-1", count: 2 }, { module_id: "m-2", count: 1 }] },
    question_count: 3,
    ...over,
  };
}

function setRoles(...roles: Role[]) {
  auth.hasRole.mockImplementation((...wanted: Role[]) => wanted.some((r) => roles.includes(r)));
}

beforeEach(() => {
  // The groups panel reads the documents' audiences (DOC-06); every document is open here.
  auth.knowledge.mockImplementation(async (path: string) => (path === "/v1/documents" ? [] : undefined));
  setRoles("instructor");
  state = {
    final: null,
    status: "draft",
    questions: {
      "m-1": [question(1, "m-1", "approved"), question(2, "m-1", "approved"), question(3, "m-1", "draft")],
      "m-2": [question(4, "m-2", "approved")],
    },
  };
  auth.get.mockImplementation(async (path: string) => {
    if (path === `/v1/courses/${COURSE}`) {
      return {
        id: COURSE,
        title: { lv: "Sardzes kurss", en: "" },
        safety_critical: false,
        medical_review: "not_performed",
        status: state.status,
        group_ids: [],
        final_test_id: state.final?.id ?? null,
        modules: [
          { id: "m-1", course_id: COURSE, position: 1, title: { lv: "Pirmais", en: "" }, document_id: "d-1", version_id: "v-1", page_count: 5, test_id: "t-1" },
          { id: "m-2", course_id: COURSE, position: 2, title: { lv: "Otrais", en: "" }, document_id: "d-2", version_id: "v-2", page_count: 5, test_id: "t-2" },
        ],
      };
    }
    if (path === "/v1/groups") return [];
    const asked = path.match(/^\/v1\/modules\/([^/]+)\/questions$/);
    if (asked) return state.questions[asked[1]] ?? [];
    if (path.startsWith("/v1/proposals?")) return [];
    if (state.final && path === `/v1/tests/${state.final.id}`) return { ...state.final };
    throw new ApiError(404, "not found");
  });
  auth.post.mockImplementation(async (path: string, body: Partial<FakeTest>) => {
    if (path === `/v1/courses/${COURSE}/final-test`) {
      state.final = fakeTest(body);
      return { ...state.final };
    }
    throw new ApiError(404, "not found");
  });
  auth.patch.mockImplementation(async (path: string, body: Partial<FakeTest>) => {
    if (state.final && path === `/v1/tests/${state.final.id}`) {
      state.final = { ...state.final, ...body };
      return { ...state.final };
    }
    throw new ApiError(404, "not found");
  });
  auth.del.mockImplementation(async (path: string) => {
    if (state.final && path === `/v1/tests/${state.final.id}`) {
      state.final = null;
      return;
    }
    throw new ApiError(404, "not found");
  });
});

afterEach(async () => {
  cleanup();
  vi.clearAllMocks();
  await i18n.changeLanguage("lv");
});

async function panel() {
  render(
    <MemoryRouter initialEntries={[`/admin/courses/${COURSE}`]}>
      <Routes>
        <Route path="/admin/courses/:courseId" element={<CourseAdminDetailPage />} />
      </Routes>
    </MemoryRouter>,
  );
  await screen.findByRole("heading", { level: 1, name: "Sardzes kurss" });
  await waitFor(() => expect(screen.getAllByText(/^Apstiprināti: \d+$/).length).toBe(2));
  return screen.getByRole("region", { name: "Noslēguma tests" });
}

async function composer(user: ReturnType<typeof userEvent.setup>, button = "Sastādīt noslēguma testu") {
  const section = await panel();
  await user.click(await within(section).findByRole("button", { name: button }));
  return { section, form: within(section).getByRole("form", { name: "Noslēguma testa sastāvs" }) };
}

async function setNumber(user: ReturnType<typeof userEvent.setup>, field: HTMLElement, value: string) {
  await user.clear(field);
  await user.type(field, value);
}

describe("an instructor composes the final test (LRN-09)", () => {
  it("LRN-09 saves a test that draws so many questions from each module", async () => {
    const user = userEvent.setup();
    const { section, form } = await composer(user);
    expect((within(form).getByLabelText("Izlozēt jautājumus no katra moduļa") as HTMLInputElement).checked).toBe(true);
    await setNumber(user, within(form).getByLabelText("1. modulis: Pirmais (apstiprināti: 2)"), "2");
    await setNumber(user, within(form).getByLabelText("2. modulis: Otrais (apstiprināti: 1)"), "1");
    await user.click(within(form).getByRole("button", { name: "Saglabāt noslēguma testu" }));

    await waitFor(() =>
      expect(auth.post).toHaveBeenCalledWith(`/v1/courses/${COURSE}/final-test`, {
        pass_mark_percent: 80,
        max_attempts: 2,
        composition: {
          mode: "random_per_module",
          per_module: [
            { module_id: "m-1", count: 2 },
            { module_id: "m-2", count: 1 },
          ],
        },
      }),
    );
    expect(await within(section).findByText("Noslēguma tests saglabāts.")).toBeTruthy();
    expect(within(section).getByText(/Katrā mēģinājumā jautājumi tiek izlozēti no moduļiem/)).toBeTruthy();
    expect(within(section).getByText("1. modulis: Pirmais: 2")).toBeTruthy();
    expect(within(section).getByText("Nokārtošanas slieksnis: 80%. Mēģinājumi: 2.")).toBeTruthy();
  });

  it("LRN-09 leaves a module out of the draw with 0", async () => {
    const user = userEvent.setup();
    const { form } = await composer(user);
    await setNumber(user, within(form).getByLabelText("2. modulis: Otrais (apstiprināti: 1)"), "0");
    await user.click(within(form).getByRole("button", { name: "Saglabāt noslēguma testu" }));
    await waitFor(() => expect(auth.post).toHaveBeenCalledTimes(1));
    expect(auth.post.mock.calls[0][1].composition.per_module).toEqual([{ module_id: "m-1", count: 2 }]);
  });

  it("LRN-09 saves a test of picked questions, with its pass mark and no attempt limit", async () => {
    const user = userEvent.setup();
    const { form } = await composer(user);
    await user.click(within(form).getByLabelText("Izvēlēties jautājumus pašam"));
    // Only approved questions are offered: a draft never reaches a test (CNT-03).
    expect(within(form).queryByLabelText("Jautājums 3")).toBeNull();
    await user.click(within(form).getByLabelText("Jautājums 1"));
    await user.click(within(form).getByLabelText("Jautājums 4"));
    await setNumber(user, within(form).getByLabelText("Nokārtošanas slieksnis (%)"), "70");
    await user.click(within(form).getByLabelText("Mēģinājumu skaits nav ierobežots"));
    await user.click(within(form).getByRole("button", { name: "Saglabāt noslēguma testu" }));

    await waitFor(() =>
      expect(auth.post).toHaveBeenCalledWith(`/v1/courses/${COURSE}/final-test`, {
        pass_mark_percent: 70,
        max_attempts: null,
        composition: { mode: "pick", question_ids: ["q-1", "q-4"] },
      }),
    );
  });

  it("LRN-09 asks for a module or a question before it calls core", async () => {
    const user = userEvent.setup();
    const { form } = await composer(user);
    await setNumber(user, within(form).getByLabelText("1. modulis: Pirmais (apstiprināti: 2)"), "0");
    await setNumber(user, within(form).getByLabelText("2. modulis: Otrais (apstiprināti: 1)"), "0");
    await user.click(within(form).getByRole("button", { name: "Saglabāt noslēguma testu" }));
    expect((await within(form).findByRole("alert")).textContent).toMatch(/vismaz vienam modulim/);
    await user.click(within(form).getByLabelText("Izvēlēties jautājumus pašam"));
    await user.click(within(form).getByRole("button", { name: "Saglabāt noslēguma testu" }));
    expect((await within(form).findByRole("alert")).textContent).toMatch(/vismaz vienu jautājumu/);
    expect(auth.post).not.toHaveBeenCalled();
  });

  it("LRN-09 shows the composed test and saves a changed composition with PATCH /v1/tests/{id}", async () => {
    const user = userEvent.setup();
    state.final = fakeTest();
    const { section, form } = await composer(user, "Labot noslēguma testu");
    expect((within(form).getByLabelText("1. modulis: Pirmais (apstiprināti: 2)") as HTMLInputElement).value).toBe("2");
    await user.click(within(form).getByLabelText("Izvēlēties jautājumus pašam"));
    await user.click(within(form).getByLabelText("Jautājums 2"));
    await user.click(within(form).getByRole("button", { name: "Saglabāt noslēguma testu" }));

    await waitFor(() =>
      expect(auth.patch).toHaveBeenCalledWith(`/v1/tests/${FINAL}`, {
        pass_mark_percent: 80,
        max_attempts: 2,
        composition: { mode: "pick", question_ids: ["q-2"] },
      }),
    );
    expect(auth.post).not.toHaveBeenCalled();
    expect(await within(section).findByText("Tests sastāv no izvēlētiem jautājumiem: 1.")).toBeTruthy();
  });

  it("LRN-09 warns when a picked question is no longer approved", async () => {
    state.final = fakeTest({ composition: { mode: "pick", question_ids: ["q-1", "q-3"] }, question_count: 1, unavailable_question_ids: ["q-3"] });
    const section = await panel();
    expect(await within(section).findByText(/1 izvēlētais jautājums šobrīd nav apstiprināts/)).toBeTruthy();
    expect(within(section).getByText("Šobrīd testā var nonākt 1 apstiprināts jautājums.")).toBeTruthy();
  });

  it("LRN-09 deletes the final test after a confirmation, and says why an attempted one stays", async () => {
    const user = userEvent.setup();
    state.final = fakeTest();
    const section = await panel();
    await user.click(await within(section).findByRole("button", { name: "Dzēst noslēguma testu" }));
    expect(auth.del).not.toHaveBeenCalled();
    auth.del.mockRejectedValueOnce(new ApiError(409, "Conflict", { code: "has_attempts", detail: "a learner has attempted this test" }));
    await user.click(within(section).getByRole("button", { name: "Jā, dzēst" }));
    expect((await within(section).findByRole("alert")).textContent).toMatch(/kāds audzēknis to jau ir kārtojis/);

    await user.click(within(section).getByRole("button", { name: "Dzēst noslēguma testu" }));
    await user.click(within(section).getByRole("button", { name: "Jā, dzēst" }));
    expect(await within(section).findByText("Noslēguma tests dzēsts.")).toBeTruthy();
    expect(auth.del).toHaveBeenLastCalledWith(`/v1/tests/${FINAL}`);
    expect(await within(section).findByRole("button", { name: "Sastādīt noslēguma testu" })).toBeTruthy();
  });

  it("LRN-09 loads the test again when core says the course already has one", async () => {
    const user = userEvent.setup();
    const { section, form } = await composer(user);
    auth.post.mockImplementationOnce(async () => {
      state.final = fakeTest();
      throw new ApiError(409, "Conflict", { code: "final_test_exists", detail: "the course already has a final test" });
    });
    await user.click(within(form).getByRole("button", { name: "Saglabāt noslēguma testu" }));
    expect((await within(section).findByRole("alert")).textContent).toMatch(/Kursam jau ir noslēguma tests/);
    expect(await within(section).findByRole("button", { name: "Labot noslēguma testu" })).toBeTruthy();
  });

  it("LRN-09 keeps the form and shows core's reason when it refuses the composition", async () => {
    const user = userEvent.setup();
    const { form } = await composer(user);
    auth.post.mockRejectedValueOnce(new ApiError(422, "Unprocessable", { detail: "pick approved questions from this course's modules" }));
    await user.click(within(form).getByRole("button", { name: "Saglabāt noslēguma testu" }));
    const alert = await within(form).findByRole("alert");
    expect(alert.textContent).toMatch(/Testu nevar saglabāt ar šādu sastāvu/);
    expect(alert.textContent).toContain("pick approved questions from this course's modules");
  });

  it("LRN-09 tells an instructor why a course without approved questions has no composer", async () => {
    state.questions = { "m-1": [question(3, "m-1", "draft")], "m-2": [] };
    const section = await panel();
    expect(await within(section).findByText(/sastāda no apstiprinātiem jautājumiem/)).toBeTruthy();
    expect(within(section).queryByRole("button", { name: "Sastādīt noslēguma testu" })).toBeNull();
  });

  it("LRN-09 shows a content owner the composition and no form: core lets instructors compose", async () => {
    setRoles("content_owner");
    state.final = fakeTest();
    const section = await panel();
    expect(await within(section).findByText(/Katrā mēģinājumā jautājumi tiek izlozēti no moduļiem/)).toBeTruthy();
    expect(within(section).queryByRole("button", { name: "Labot noslēguma testu" })).toBeNull();
    expect(within(section).queryByRole("button", { name: "Dzēst noslēguma testu" })).toBeNull();
  });
});
