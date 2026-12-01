// The question statistics page (ANA-02, ANA-03, LRN-15, SEC-19) against a stubbed core: no network.
// What the numbers mean belongs to core's tests; the page must ask for the right operations, order
// nothing itself, and show what it is given, without a learner.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../auth/api";
import i18n from "../i18n";
import { routes } from "../routes";
import type { QuestionStats, QuestionVersionStats } from "../questionstats/types";
import QuestionStatsPage from "./QuestionStatsPage";

const auth = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));

const COURSE = "c0000000-0000-4000-8000-000000000001";
const MODULE = "a0000000-0000-4000-8000-000000000001";

function numbers(over: Partial<QuestionVersionStats> = {}): QuestionVersionStats {
  return {
    version: null,
    answers: 0,
    misses: 0,
    miss_rate_percent: null,
    awaiting_grade: 0,
    options: [],
    ai_grades: 0,
    ai_overrides: 0,
    override_rate_percent: null,
    open_reports: 0,
    ...over,
  };
}

function stats(id: string, totals: Partial<QuestionVersionStats>, versions: QuestionVersionStats[]): QuestionStats {
  return {
    question_id: id,
    module_id: MODULE,
    course_id: COURSE,
    type: "single",
    status: "approved",
    current_version: 2,
    totals: numbers(totals),
    versions,
  };
}

const HARD = stats("q-1", { answers: 5, misses: 4, miss_rate_percent: 80, open_reports: 1 }, [
  numbers({
    version: 2,
    answers: 1,
    misses: 1,
    miss_rate_percent: 100,
    options: [{ option_id: "a", correct: true, chosen: 0, share_percent: 0 }],
  }),
  numbers({
    version: 1,
    answers: 4,
    misses: 3,
    miss_rate_percent: 75,
    ai_grades: 4,
    ai_overrides: 1,
    override_rate_percent: 25,
    open_reports: 1,
    options: [
      { option_id: "a", correct: true, chosen: 1, share_percent: 25 },
      { option_id: "b", correct: false, chosen: 3, share_percent: 75 },
    ],
  }),
]);
const EASY = stats("q-2", { answers: 5, misses: 0, miss_rate_percent: 0 }, [numbers({ version: 2, answers: 5 })]);

const REPORT = {
  id: "r-1",
  target: { type: "question", question_id: "q-1" },
  course_id: COURSE,
  module_id: MODULE,
  question_version: 1,
  status: "open",
  reporter_role: "learner",
  note: "Atbilde nav skaidra.",
  created_at: "2026-11-30T09:00:00Z",
  closed_by: null,
  closed_at: null,
  owner_note: null,
};

function stub(statsReply: unknown = [HARD, EASY]) {
  auth.get.mockImplementation(async (path: string) => {
    if (path === "/v1/catalog/courses")
      return [{ id: COURSE, title: { lv: "Pirmā palīdzība", en: "First aid" }, status: "published", safety_critical: true, module_count: 1, group_ids: [], updated_at: "" }];
    if (path === `/v1/courses/${COURSE}`)
      return { id: COURSE, title: { lv: "Pirmā palīdzība", en: "First aid" }, modules: [{ id: MODULE, position: 1, title: { lv: "Žņaugs", en: "Tourniquet" } }] };
    if (path === `/v1/modules/${MODULE}/questions`)
      return [
        { id: "q-1", text: { lv: "Kur liek žņaugu?", en: "Where?" } },
        { id: "q-2", text: { lv: "Kas jādara vispirms?", en: "First?" } },
      ];
    if (path.startsWith(`/v1/courses/${COURSE}/question-stats`)) {
      if (statsReply instanceof ApiError) throw statsReply;
      return statsReply;
    }
    if (path.startsWith("/v1/problem-reports")) return [REPORT];
    throw new Error(`unexpected ${path}`);
  });
}

beforeEach(async () => {
  await i18n.changeLanguage("lv");
  window.history.pushState({}, "", `/question-stats?course=${COURSE}&question=q-1`);
  stub();
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("question statistics", () => {
  it("ANA-02 lists each question with answers, miss rate, reports, and override rate", async () => {
    render(<QuestionStatsPage />);
    const row = (await screen.findByText("Kur liek žņaugu?", { selector: "button" })).closest("tr")!;
    const cells = within(row).getAllByRole("cell").map((c) => c.textContent);
    expect(cells).toEqual(["5", "80%", "1", "nav"]);
    const easy = screen.getByText("Kas jādara vispirms?", { selector: "button" }).closest("tr")!;
    expect(within(easy).getAllByRole("cell").map((c) => c.textContent)).toEqual(["5", "0%", "0", "nav"]);
  });

  it("ANA-02 asks core for the sort and the minimum, and shows core's order as given", async () => {
    render(<QuestionStatsPage />);
    await screen.findByText("Kur liek žņaugu?", { selector: "button" });
    expect(auth.get).toHaveBeenCalledWith(`/v1/courses/${COURSE}/question-stats?sort=miss_rate&min_answers=0`);
    await userEvent.selectOptions(screen.getByLabelText("Kārtot pēc"), "open_reports");
    await waitFor(() =>
      expect(auth.get).toHaveBeenCalledWith(`/v1/courses/${COURSE}/question-stats?sort=open_reports&min_answers=0`),
    );
    const min = screen.getByLabelText("Vismaz tik atbilžu");
    await userEvent.clear(min);
    await userEvent.type(min, "5");
    await waitFor(() =>
      expect(auth.get).toHaveBeenCalledWith(`/v1/courses/${COURSE}/question-stats?sort=open_reports&min_answers=5`),
    );
  });

  it("ANA-03 opens the question the dashboard linked: versions, option shares, AI overrides", async () => {
    render(<QuestionStatsPage />);
    const v1 = await screen.findByRole("region", { name: "1. versija" });
    expect(within(v1).getByText(/Atbildes: 4/)).toBeTruthy();
    expect(within(v1).getByText("1 no 4 MI vērtējumiem labots (25%)")).toBeTruthy();
    expect(within(v1).getByText(/izvēlēts 3 \(75%\)/)).toBeTruthy();
    const v2 = screen.getByRole("region", { name: "2. versija" });
    expect(within(v2).getByText("MI vērtējumu nav.")).toBeTruthy();
  });

  it("LRN-15 shows the open reports of the question with the reporter's role only", async () => {
    render(<QuestionStatsPage />);
    const reports = await screen.findByRole("region", { name: "Atvērtie ziņojumi" });
    expect(within(reports).getByText("Atbilde nav skaidra.")).toBeTruthy();
    expect(within(reports).getByText(/No: audzēknis/)).toBeTruthy();
  });

  it("SEC-19 says so when core answers 404 for a course the instructor did not build", async () => {
    stub(new ApiError(404, "not found"));
    render(<QuestionStatsPage />);
    expect(await screen.findByText("Šī kursa rādītājus lasīt nedrīkst.")).toBeTruthy();
  });

  it("ANA-02 offers the page to instructors and content owners, not to learners", () => {
    const route = routes.find((r) => r.path === "/question-stats");
    expect(route?.roles).toEqual(["instructor", "content_owner"]);
  });
});
