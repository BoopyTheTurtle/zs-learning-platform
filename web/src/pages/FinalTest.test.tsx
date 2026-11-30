// The final test for a learner (#230): the course page shows it locked with the reason, open
// with the attempts left, or done with the result (LRN-09), and the test page takes it through the
// existing attempt routes. Passing completes the course by rule; an instructor confirms competence
// (LRN-13). Core is faked: no network.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import { ApiError } from "../auth/api";
import type { CourseProgress, FinalTestProgress } from "../courses/types";
import type { TestAttempt, TestResult } from "../moduletest/types";
import { routes, visibleTo } from "../routes";
import CoursePage from "./CoursePage";
import FinalTestPage from "./FinalTestPage";

const auth = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../knowledge/PageViewer", () => ({ default: () => <div data-testid="viewer" /> }));

const COURSE = "c0000000-0000-4000-8000-000000000001";
const FINAL = "f0000000-0000-4000-8000-000000000001";
const ATTEMPT = "b0000000-0000-4000-8000-000000000001";

const MODULES = [1, 2].map((n) => ({
  id: `m-${n}`,
  course_id: COURSE,
  position: n,
  title: { lv: `Modulis ${n}`, en: `Module ${n}` },
  document_id: `d-${n}`,
  version_id: `v-${n}`,
  page_count: 3,
  test_id: `t-${n}`,
}));

function moduleProgress(n: number, done: boolean) {
  return {
    module_id: `m-${n}`,
    position: n,
    title: { lv: `Modulis ${n}`, en: `Module ${n}` },
    status: done ? "completed" : "in_progress",
    slides_viewed: done ? 3 : 1,
    slide_count: 3,
    slides_complete: done,
    test: { test_id: `t-${n}`, pass_mark_percent: 80, attempts: done ? 1 : 0, best_score_percent: done ? 90 : null, last_score_percent: done ? 90 : null, passed: done, awaiting_review: false },
    completed_at: done ? "2026-12-01T09:00:00Z" : null,
  };
}

function final(over: Partial<FinalTestProgress> = {}): FinalTestProgress {
  return { test_id: FINAL, state: "open", attempts_used: 0, max_attempts: 2, best_score_percent: null, ...over };
}

const QUESTIONS = [
  { id: "q-1", version: 1, type: "single" as const, text: "Kam sargs ziņo trauksmes gadījumā?", options: [{ id: "a", text: "Dežūrdaļai" }, { id: "b", text: "Nevienam" }] },
  { id: "q-2", version: 1, type: "single" as const, text: "Kad reģistrē ziņojumu?", options: [{ id: "a", text: "Tajā pašā minūtē" }, { id: "b", text: "Nākamajā dienā" }] },
];

function attempt(over: Partial<TestAttempt> = {}): TestAttempt {
  return { id: ATTEMPT, test_id: FINAL, number: 1, state: "open", attempts_left: 1, questions: QUESTIONS, ...over };
}

function result(passed: boolean, over: Partial<TestResult> = {}): TestResult {
  return {
    attempt_id: ATTEMPT,
    number: 1,
    status: "final",
    total: 2,
    correct: passed ? 2 : 1,
    score_percent: passed ? 100 : 50,
    pass_mark_percent: 80,
    passed,
    pending_answers: 0,
    answers: QUESTIONS.map((q, i) => ({
      answer_id: `ans-${i + 1}`,
      question_id: q.id,
      type: "single",
      answer: { option_ids: [passed || i === 0 ? "a" : "b"] },
      correct: passed || i === 0,
      correct_option_ids: ["a"],
      explanation: "Tā nosaka kārtība.",
      source: { document_id: `d-${i + 1}`, version_id: `v-${i + 1}`, page: 2 },
      grade: { evaluated_by: "rule" },
      review: { state: "none" },
    })),
    ...over,
  };
}

let state: { finalTestId: string | null; done: boolean[]; final: FinalTestProgress | null; progressFails: boolean };

function progress(): CourseProgress {
  const modules = state.done.map((done, i) => moduleProgress(i + 1, done));
  return {
    course_id: COURSE,
    learner_id: "learner1",
    modules,
    final_test: state.final,
    modules_completed: state.done.filter(Boolean).length,
    modules_total: modules.length,
    rule_complete: false,
  } as CourseProgress;
}

beforeEach(() => {
  state = { finalTestId: FINAL, done: [true, true], final: final(), progressFails: false };
  auth.get.mockImplementation(async (path: string) => {
    if (path === `/v1/courses/${COURSE}`) {
      return { id: COURSE, title: { lv: "Sardzes kurss", en: "Guard course" }, description: null, safety_critical: false, medical_review: "not_performed", status: "published", group_ids: ["g-1"], modules: MODULES, final_test_id: state.finalTestId };
    }
    if (path === `/v1/courses/${COURSE}/progress`) {
      if (state.progressFails) throw new ApiError(500, "boom");
      return progress();
    }
    if (path === `/v1/tests/${FINAL}`) return { id: FINAL, course_id: COURSE, kind: "final", module_id: null, pass_mark_percent: 80, max_attempts: 2, question_count: 6 };
    if (path.startsWith(`/v1/test-attempts/${ATTEMPT}`)) return attempt();
    throw new ApiError(404, "not found");
  });
  auth.post.mockImplementation(async (path: string) => {
    if (path.startsWith(`/v1/tests/${FINAL}/attempts`)) return attempt();
    if (path.startsWith(`/v1/test-attempts/${ATTEMPT}/submit`)) return result(true);
    throw new ApiError(404, "not found");
  });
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
        <Route path="/courses/:courseId/final-test" element={<FinalTestPage />} />
        <Route path="/modules/:moduleId" element={<p>Moduļa lapa</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

async function coursePanel() {
  app(`/courses/${COURSE}`);
  return screen.findByRole("region", { name: "Noslēguma tests" });
}

async function answerAll(user: ReturnType<typeof userEvent.setup>) {
  for (const q of QUESTIONS) {
    const field = screen.getByRole("group", { name: new RegExp(q.text.replace("?", "\\?")) });
    await user.click(within(field).getByLabelText(q.options[0].text));
  }
}

describe("the final test on the course page (LRN-09)", () => {
  it("LRN-09 shows it locked with the reason and the module to go on with", async () => {
    state.done = [true, false];
    state.final = final({ state: "locked" });
    const panel = await coursePanel();
    expect(await within(panel).findByText(/Noslēguma tests atvērsies, kad būs pabeigti visi moduļi/)).toBeTruthy();
    expect(within(panel).getByText("Pabeigti moduļi: 1 no 2.")).toBeTruthy();
    expect(within(panel).getByRole("link", { name: "Turpināt ar 2. moduli" }).getAttribute("href")).toBe("/modules/m-2");
    expect(within(panel).queryByRole("link", { name: /noslēguma testu/ })).toBeNull();
  });

  it("LRN-09 shows it open with the attempts left and leads to the test", async () => {
    state.final = final({ attempts_used: 1, best_score_percent: 60 });
    const panel = await coursePanel();
    expect(await within(panel).findByText("Atlikuši mēģinājumi: 1 no 2.")).toBeTruthy();
    expect(within(panel).getByText(/Tests ir nokārtots no 80%/)).toBeTruthy();
    expect(within(panel).getByText("Labākais rezultāts līdz šim: 60%.")).toBeTruthy();
    expect(within(panel).getByRole("link", { name: "Kārtot noslēguma testu" }).getAttribute("href")).toBe(`/courses/${COURSE}/final-test`);
  });

  it("LRN-09 says so when the attempts are not limited", async () => {
    state.final = final({ max_attempts: null });
    const panel = await coursePanel();
    expect(await within(panel).findByText("Mēģinājumu skaits nav ierobežots.")).toBeTruthy();
  });

  it("LRN-09 LRN-13 shows the result when it is passed, and that an instructor confirms competence", async () => {
    state.final = final({ state: "passed", attempts_used: 1, best_score_percent: 90 });
    const panel = await coursePanel();
    expect(await within(panel).findByText("Noslēguma tests nokārtots. Jūsu rezultāts: 90%.")).toBeTruthy();
    expect(within(panel).getByText(/Kompetenci apstiprina instruktors/)).toBeTruthy();
    expect(within(panel).queryByRole("link", { name: /noslēguma testu/ })).toBeNull();
  });

  it("LRN-09 shows the result when no attempt is left, and whom to ask", async () => {
    state.final = final({ state: "exhausted", attempts_used: 2, best_score_percent: 70 });
    const panel = await coursePanel();
    expect(await within(panel).findByText(/Visi mēģinājumi ir izmantoti, un tests nav nokārtots/)).toBeTruthy();
    expect(within(panel).getByText("Labākais rezultāts: 70%.")).toBeTruthy();
    expect(within(panel).getByText(/Vērsieties pie sava instruktora/)).toBeTruthy();
    expect(within(panel).queryByRole("link", { name: /noslēguma testu/ })).toBeNull();
  });

  it("LRN-09 shows no final test for a course without one", async () => {
    state.finalTestId = null;
    state.final = null;
    app(`/courses/${COURSE}`);
    await screen.findByRole("heading", { level: 1, name: "Sardzes kurss" });
    await screen.findByText("2 no 2 moduļiem pabeigti");
    expect(screen.queryByRole("region", { name: "Noslēguma tests" })).toBeNull();
  });

  it("LRN-09 still leads to the test page when the progress cannot be read", async () => {
    state.progressFails = true;
    const panel = await coursePanel();
    expect(await within(panel).findByText(/Noslēguma testa stāvokli neizdevās ielādēt/)).toBeTruthy();
    expect(within(panel).getByRole("link", { name: "Atvērt noslēguma testu" }).getAttribute("href")).toBe(`/courses/${COURSE}/final-test`);
  });
});

describe("taking the final test (LRN-09)", () => {
  it("LRN-09 opens no attempt until the learner starts: attempts are limited", async () => {
    app(`/courses/${COURSE}/final-test`);
    expect(await screen.findByRole("button", { name: "Sākt testu" })).toBeTruthy();
    expect(screen.getByText("Atlikuši mēģinājumi: 2 no 2.")).toBeTruthy();
    expect(auth.post).not.toHaveBeenCalled();
  });

  it("LRN-09 LRN-13 starts, answers, submits, and shows the result", async () => {
    const user = userEvent.setup();
    app(`/courses/${COURSE}/final-test`);
    await user.click(await screen.findByRole("button", { name: "Sākt testu" }));
    expect(auth.post).toHaveBeenCalledWith(`/v1/tests/${FINAL}/attempts?lang=lv`);

    await screen.findByText(QUESTIONS[0].text);
    const send = screen.getByRole("button", { name: /Pārbaudīt atbildes/ }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    await answerAll(user);
    await user.click(send);

    expect(await screen.findByRole("heading", { name: "Noslēguma tests nokārtots" })).toBeTruthy();
    expect(auth.post).toHaveBeenCalledWith(`/v1/test-attempts/${ATTEMPT}/submit?lang=lv`, {
      answers: [
        { question_id: "q-1", option_ids: ["a"] },
        { question_id: "q-2", option_ids: ["a"] },
      ],
    });
    expect(screen.getByText(/Rezultāts: 100% \(2 no 2 pareizi\)/)).toBeTruthy();
    expect(screen.getByText(/Kompetenci apstiprina instruktors/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Mēģināt vēlreiz" })).toBeNull();
    for (const link of screen.getAllByRole("link", { name: "Atpakaļ uz kursu" })) expect(link.getAttribute("href")).toBe(`/courses/${COURSE}`);
  });

  it("LRN-09 offers another attempt after a failed one while one is left", async () => {
    const user = userEvent.setup();
    auth.post.mockImplementation(async (path: string) => {
      if (path.startsWith(`/v1/tests/${FINAL}/attempts`)) return attempt({ attempts_left: 1 });
      return result(false);
    });
    app(`/courses/${COURSE}/final-test`);
    await user.click(await screen.findByRole("button", { name: "Sākt testu" }));
    await screen.findByText(QUESTIONS[0].text);
    await answerAll(user);
    await user.click(screen.getByRole("button", { name: /Pārbaudīt atbildes/ }));
    expect(await screen.findByRole("heading", { name: "Vēl nenokārtots" })).toBeTruthy();
    expect(screen.getByText("Atlikuši mēģinājumi: 1.")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Mēģināt vēlreiz" }));
    await waitFor(() => expect(auth.post.mock.calls.filter(([path]) => String(path).startsWith(`/v1/tests/${FINAL}/attempts`)).length).toBe(2));
    expect(await screen.findByRole("button", { name: /Pārbaudīt atbildes/ })).toBeTruthy();
  });

  it("LRN-09 offers no further attempt after the last failed one, and says whom to ask", async () => {
    const user = userEvent.setup();
    auth.post.mockImplementation(async (path: string) => {
      if (path.startsWith(`/v1/tests/${FINAL}/attempts`)) return attempt({ number: 2, attempts_left: 0 });
      return result(false, { number: 2 });
    });
    app(`/courses/${COURSE}/final-test`);
    await user.click(await screen.findByRole("button", { name: "Sākt testu" }));
    await screen.findByText(QUESTIONS[0].text);
    await answerAll(user);
    await user.click(screen.getByRole("button", { name: /Pārbaudīt atbildes/ }));
    await screen.findByRole("heading", { name: "Vēl nenokārtots" });
    expect(screen.getByText(/Visi mēģinājumi ir izmantoti/)).toBeTruthy();
    expect(screen.getByText(/Vērsieties pie sava instruktora/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Mēģināt vēlreiz" })).toBeNull();
  });

  it("LRN-09 shows the locked reason and no start button while a module is incomplete", async () => {
    state.done = [true, false];
    state.final = final({ state: "locked" });
    app(`/courses/${COURSE}/final-test`);
    expect(await screen.findByText(/Noslēguma tests atvērsies, kad būs pabeigti visi moduļi/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Sākt testu" })).toBeNull();
    expect(screen.getAllByRole("link", { name: "Atpakaļ uz kursu" }).length).toBeGreaterThan(0);
  });

  it("LRN-09 takes core's refusal as the last word when the state changed meanwhile", async () => {
    const user = userEvent.setup();
    auth.post.mockRejectedValue(new ApiError(409, "Conflict", { code: "modules_incomplete", detail: "the final test opens when every module is complete" }));
    app(`/courses/${COURSE}/final-test`);
    await user.click(await screen.findByRole("button", { name: "Sākt testu" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/atvērsies, kad būs pabeigti visi moduļi/);
    cleanup();
    auth.post.mockRejectedValue(new ApiError(409, "Conflict", { code: "attempts_exhausted", detail: "no attempt is left at this test" }));
    app(`/courses/${COURSE}/final-test`);
    await user.click(await screen.findByRole("button", { name: "Sākt testu" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/Visi mēģinājumi ir izmantoti/);
  });

  it("LRN-09 continues the open attempt when it is the last one", async () => {
    state.final = final({ attempts_used: 2 });
    app(`/courses/${COURSE}/final-test`);
    expect(await screen.findByText(/Jums ir iesākts pēdējais mēģinājums/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Turpināt testu" })).toBeTruthy();
  });

  it("LRN-09 says so when the course has no final test", async () => {
    state.finalTestId = null;
    state.final = null;
    app(`/courses/${COURSE}/final-test`);
    expect((await screen.findByRole("alert")).textContent).toMatch(/Šim kursam nav noslēguma testa/);
    expect(screen.getAllByRole("link", { name: "Atpakaļ uz kursu" }).length).toBeGreaterThan(0);
  });

  it("LRN-09 has a route for learners only", () => {
    const route = routes.find((r) => r.path === "/courses/:courseId/final-test")!;
    expect(visibleTo(route, ["learner"])).toBe(true);
    expect(visibleTo(route, ["instructor"])).toBe(false);
  });
});
