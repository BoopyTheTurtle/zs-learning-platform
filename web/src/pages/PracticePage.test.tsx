// Practice outside graded tests (#225): the module page and the course page start a session, the
// page asks one question at a time, says why the rule chose it, and gives the feedback at once
// (LRN-01, LRN-04). Practice changes no score or progress (LRN-09). Core is faked: no network.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import { ApiError } from "../auth/api";
import type { GradedAnswer, TestAttempt, TestResult } from "../moduletest/types";
import { routes, visibleTo } from "../routes";
import CoursePage from "./CoursePage";
import ModulePage from "./ModulePage";
import PracticePage from "./PracticePage";

const auth = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../knowledge/PageViewer", () => ({ default: () => <div data-testid="viewer" /> }));

const COURSE = "c0000000-0000-4000-8000-000000000001";
const MODULE = "a0000000-0000-4000-8000-000000000001";
const ATTEMPT = "b0000000-0000-4000-8000-000000000001";

const MODULE_JSON = {
  id: MODULE,
  course_id: COURSE,
  position: 1,
  title: { lv: "Sardzes dienests", en: "Guard duty" },
  outcomes: null,
  document_id: "d-1",
  version_id: "v-1",
  page_count: 3,
  test_id: "t-1",
};

const QUESTIONS = [
  { id: "q-1", version: 1, type: "single" as const, text: "Kam sargs ziņo trauksmes gadījumā?", options: [{ id: "a", text: "Dežūrdaļai" }, { id: "b", text: "Nevienam" }], reason: "weak_topic" as const, level: 2 },
  { id: "q-2", version: 1, type: "single" as const, text: "Kad reģistrē ziņojumu?", options: [{ id: "a", text: "Tajā pašā minūtē" }, { id: "b", text: "Nākamajā dienā" }], reason: "stretch" as const, level: 2 },
];

function graded(index: number, chosen: string): GradedAnswer {
  return {
    answer_id: `ans-${index + 1}`,
    question_id: QUESTIONS[index].id,
    type: "single",
    answer: { option_ids: [chosen] },
    correct: chosen === "a",
    correct_option_ids: ["a"],
    explanation: "Tā nosaka kārtība.",
    source: { document_id: "d-1", version_id: "v-1", page: 2 },
    grade: { evaluated_by: "rule" },
    review: { state: "none" },
  };
}

let given: GradedAnswer[];
let submitted: boolean;
let startStatus: number | null;

function result(): TestResult {
  const correct = given.filter((a) => a.correct).length;
  return {
    attempt_id: ATTEMPT,
    number: 1,
    status: "final",
    total: given.length,
    correct,
    score_percent: given.length ? Math.round((correct * 100) / given.length) : null,
    pass_mark_percent: null,
    passed: null,
    pending_answers: 0,
    answers: given,
  };
}

function attempt(moduleId: string | null = MODULE): TestAttempt {
  return {
    id: ATTEMPT,
    test_id: null,
    kind: "practice",
    module_id: moduleId,
    course_id: COURSE,
    number: 1,
    state: submitted ? "submitted" : "open",
    attempts_left: null,
    questions: QUESTIONS,
    practice_answers: given,
    ...(submitted ? { result: result() } : {}),
  };
}

beforeEach(() => {
  given = [];
  submitted = false;
  startStatus = null;
  auth.get.mockImplementation(async (path: string) => {
    if (path === `/v1/modules/${MODULE}`) return MODULE_JSON;
    if (path === `/v1/courses/${COURSE}`) {
      return { id: COURSE, title: { lv: "Sardzes kurss", en: "Guard course" }, description: null, safety_critical: false, medical_review: "not_performed", status: "published", group_ids: ["g-1"], modules: [MODULE_JSON], final_test_id: null };
    }
    if (path === `/v1/courses/${COURSE}/progress`) throw new ApiError(500, "boom");
    if (path.startsWith(`/v1/test-attempts/${ATTEMPT}`)) return attempt();
    throw new ApiError(404, "not found");
  });
  auth.post.mockImplementation(async (path: string, body?: { question_id: string; option_ids: string[] }) => {
    if (path.startsWith(`/v1/modules/${MODULE}/practice-attempts`) || path.startsWith(`/v1/courses/${COURSE}/practice-attempts`)) {
      if (startStatus) throw new ApiError(startStatus, "refused");
      if (submitted) {
        given = [];
        submitted = false;
      }
      return attempt(path.includes("/modules/") ? MODULE : null);
    }
    if (path.startsWith(`/v1/test-attempts/${ATTEMPT}/answers`)) {
      const index = QUESTIONS.findIndex((q) => q.id === body!.question_id);
      const answer = graded(index, body!.option_ids[0]);
      given = [...given, answer];
      submitted = given.length === QUESTIONS.length;
      return { answer, state: submitted ? "submitted" : "open", remaining: QUESTIONS.length - given.length, level: 1 };
    }
    if (path.startsWith(`/v1/test-attempts/${ATTEMPT}/submit`)) {
      submitted = true;
      return result();
    }
    throw new ApiError(404, "not found");
  });
  auth.put.mockResolvedValue({});
  window.scrollTo = vi.fn();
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
        <Route path="/courses/:courseId" element={<CoursePage />} />
        <Route path="/courses/:courseId/practice" element={<PracticePage />} />
        <Route path="/modules/:moduleId" element={<ModulePage />} />
        <Route path="/modules/:moduleId/practice" element={<PracticePage />} />
      </Routes>
    </MemoryRouter>,
  );
}

async function choose(user: ReturnType<typeof userEvent.setup>, question: (typeof QUESTIONS)[number], option: string) {
  const field = await screen.findByRole("group", { name: new RegExp(question.text.replace("?", "\\?")) });
  await user.click(within(field).getByLabelText(option));
  await user.click(screen.getByRole("button", { name: "Pārbaudīt atbildi" }));
}

describe("starting practice (LRN-01)", () => {
  it("LRN-01 the module page leads to practice on that module", async () => {
    app(`/modules/${MODULE}`);
    const link = await screen.findByRole("link", { name: "Trenēties" });
    expect(link.getAttribute("href")).toBe(`/modules/${MODULE}/practice`);
    expect(screen.getByText(/Treniņš neietekmē vērtējumu/)).toBeTruthy();
  });

  it("LRN-01 the course page leads to practice across the course", async () => {
    app(`/courses/${COURSE}`);
    const link = await screen.findByRole("link", { name: "Trenēties visā kursā" });
    expect(link.getAttribute("href")).toBe(`/courses/${COURSE}/practice`);
  });

  it("LRN-01 only learners reach the practice pages", () => {
    const practice = routes.filter((r) => r.path.endsWith("/practice"));
    expect(practice.map((r) => r.path).sort()).toEqual(["/courses/:courseId/practice", "/modules/:moduleId/practice"]);
    for (const route of practice) {
      expect(visibleTo(route, ["learner"])).toBe(true);
      expect(visibleTo(route, ["instructor", "content_owner", "admin"])).toBe(false);
    }
  });
});

describe("a practice session (LRN-01, LRN-04, LRN-09)", () => {
  it("LRN-01 LRN-04 asks one question at a time, says why, and gives the feedback at once", async () => {
    const user = userEvent.setup();
    app(`/modules/${MODULE}/practice`);

    expect(await screen.findByText(/Treniņš neietekmē vērtējumu/)).toBeTruthy();
    expect(await screen.findByText("Izvēlēts, jo šajā tēmā jums ir bijušas kļūdas.")).toBeTruthy();
    expect(screen.getByText("2. līmenis")).toBeTruthy();
    expect(screen.queryByText(QUESTIONS[1].text)).toBeNull();
    expect(auth.post.mock.calls[0][0]).toBe(`/v1/modules/${MODULE}/practice-attempts?lang=lv`);

    await choose(user, QUESTIONS[0], "Nevienam");
    expect(auth.post).toHaveBeenCalledWith(`/v1/test-attempts/${ATTEMPT}/answers?lang=lv`, { question_id: "q-1", option_ids: ["b"] });
    expect(await screen.findByText("Nepareizi")).toBeTruthy();
    expect(screen.getByText("Tā nosaka kārtība.")).toBeTruthy();
    expect(screen.getByText("Pareizā atbilde")).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Nākamais jautājums" }));
    expect(await screen.findByText("Izvēlēts, jo tas ir vienu līmeni augstāk par jūsu līmeni.")).toBeTruthy();
    await choose(user, QUESTIONS[1], "Tajā pašā minūtē");
    expect(await screen.findByText("Pareizi")).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Pabeigt treniņu" }));
    expect(await screen.findByRole("heading", { name: "Treniņš pabeigts" })).toBeTruthy();
    expect(screen.getByText("Pareizi atbildēts: 1 no 2.")).toBeTruthy();
    expect(screen.getAllByRole("link", { name: "Atpakaļ uz kursu" })[1].getAttribute("href")).toBe(`/courses/${COURSE}`);
  });

  it("LRN-01 resumes an open session at its first unanswered question", async () => {
    given = [graded(0, "a")];
    app(`/modules/${MODULE}/practice`);
    expect(await screen.findByRole("group", { name: new RegExp(QUESTIONS[1].text.replace("?", "\\?")) })).toBeTruthy();
    expect(screen.getByText("2. jautājums no 2")).toBeTruthy();
  });

  it("LRN-09 ends early without answering the rest, and a new session can start", async () => {
    const user = userEvent.setup();
    app(`/courses/${COURSE}/practice`);
    await choose(user, QUESTIONS[0], "Dežūrdaļai");
    await screen.findByText("Pareizi");
    expect(auth.post.mock.calls[0][0]).toBe(`/v1/courses/${COURSE}/practice-attempts?lang=lv`);

    await user.click(screen.getByRole("button", { name: "Beigt treniņu" }));
    expect(auth.post).toHaveBeenCalledWith(`/v1/test-attempts/${ATTEMPT}/submit?lang=lv`, { answers: [] });
    expect(await screen.findByText("Pareizi atbildēts: 1 no 1.")).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Jauns treniņš" }));
    expect(await screen.findByRole("group", { name: new RegExp(QUESTIONS[0].text.replace("?", "\\?")) })).toBeTruthy();
  });

  it("CNT-03 says so when no approved question exists", async () => {
    startStatus = 404;
    app(`/modules/${MODULE}/practice`);
    expect((await screen.findByRole("alert")).textContent).toContain("Treniņam vēl nav apstiprinātu jautājumu");
  });

  it("LRN-01 shows the session in English", async () => {
    await i18n.changeLanguage("en");
    app(`/modules/${MODULE}/practice`);
    expect(await screen.findByText("Chosen because you have missed this topic before.")).toBeTruthy();
    await waitFor(() => expect(screen.getByRole("button", { name: "Check answer" })).toBeTruthy());
  });
});
