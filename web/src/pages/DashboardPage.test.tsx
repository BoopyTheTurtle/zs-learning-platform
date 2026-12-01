// The instructor's group dashboard (ANA-07, ANA-02, LRN-04) against a stubbed core: no network. The
// fixtures hold the module-level shape of contracts/core.openapi.yaml and none of the retired
// lesson-level fields, so a page that still reads one shows a gap here. What core counts belongs to
// core's tests; the page must ask for the right operations and show what it was given.
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../auth/api";
import type { CourseProgress } from "../courses/types";
import type { GroupDashboard, InstructorRecommendation, ModuleRef } from "../dashboard/types";
import i18n from "../i18n";
import { routes } from "../routes";
import DashboardPage from "./DashboardPage";

const auth = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));

const AID = "c0000000-0000-4000-8000-000000000001";
const LAW = "c0000000-0000-4000-8000-000000000002";
const BLEEDING: ModuleRef = { id: "a0000000-0000-4000-8000-000000000001", course_id: AID, title: "Asiņošanas apturēšana" };
const AIRWAY: ModuleRef = { id: "a0000000-0000-4000-8000-000000000002", course_id: AID, title: "Elpceļi" };

function progress(courseId: string, learner: string, completed: number, total: number, final: CourseProgress["final_test"]): CourseProgress {
  return {
    course_id: courseId,
    learner_id: learner,
    modules: [],
    final_test: final,
    modules_completed: completed,
    modules_total: total,
    rule_complete: false,
  };
}

const BOARD: GroupDashboard = {
  group: { id: "g-1", label: "Grupa Alfa" },
  generated_at: "2026-11-30T09:00:00Z",
  courses: [
    { id: AID, title: { lv: "Pirmā palīdzība", en: "First aid" }, modules_total: 2, has_final_test: true },
    { id: LAW, title: { lv: "Normatīvie akti", en: "Legislation" }, modules_total: 3, has_final_test: false },
  ],
  summary: { learners: 2, answers: 9, misses: 4, last_answer_at: "2026-11-30T08:59:00Z" },
  weak_topics: [
    { topic: "cuf-tourniquet", title: "Žņaugs", learners: 1, misses: 3, answers: 4 },
    { topic: "cuf-airway", title: "Elpceļu atbrīvošana", learners: 11, misses: 12, answers: 30 },
  ],
  most_missed: [
    { question_id: "q-1", module: BLEEDING, text: "Kur liek žņaugu?", critical: true, answers: 4, misses: 3, miss_rate_percent: 75 },
  ],
  learners: [
    {
      id: "zs-learner-aaa1",
      modules_completed: 3,
      modules_total: 5,
      courses: [
        progress(AID, "zs-learner-aaa1", 2, 2, { test_id: "t-1", state: "passed", attempts_used: 1, max_attempts: 3, best_score_percent: 90 }),
        progress(LAW, "zs-learner-aaa1", 1, 3, null),
      ],
      answers: 5,
      misses: 3,
      last_answer_at: "2026-11-30T08:59:00Z",
      weak_topics: ["Žņaugs"],
    },
    {
      id: "zs-learner-bbb2",
      modules_completed: 0,
      modules_total: 5,
      courses: [
        progress(AID, "zs-learner-bbb2", 0, 2, { test_id: "t-1", state: "locked", attempts_used: 0, max_attempts: 3, best_score_percent: null }),
        progress(LAW, "zs-learner-bbb2", 0, 3, null),
      ],
      answers: 4,
      misses: 1,
      last_answer_at: null,
      weak_topics: [],
    },
  ],
};

const FLAGS: InstructorRecommendation = {
  audience: "instructor",
  effect: "flag_for_review",
  learner_id: "zs-learner-aaa1",
  generated_at: "2026-11-30T09:00:00Z",
  threshold: 2,
  flags: [
    { kind: "weak_topic", topic: "cuf-tourniquet", title: "Žņaugs", misses: 3, answers: 4, critical_misses: 1, modules: [BLEEDING, AIRWAY], recommended_module: BLEEDING },
  ],
  automatic_sequence_change: "off",
};

const DASHBOARD_PATH = "/v1/groups/g-1/dashboard?lang=lv";
const FLAGS_PATH = "/v1/learners/zs-learner-aaa1/recommendations?lang=lv";

function stub(board: GroupDashboard = BOARD) {
  auth.get.mockImplementation(async (path: string) => {
    if (path === "/v1/groups") return [{ id: "g-1", label: "Grupa Alfa", member_role: "instructor" }];
    if (path === DASHBOARD_PATH) return board;
    if (path === FLAGS_PATH) return FLAGS;
    throw new ApiError(404, "not found");
  });
}

function open() {
  render(
    <MemoryRouter>
      <DashboardPage />
    </MemoryRouter>,
  );
}

async function section(name: string): Promise<HTMLElement> {
  return (await screen.findByRole("heading", { name })).closest("section")!;
}

beforeEach(async () => {
  stub();
  await i18n.changeLanguage("lv");
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("group dashboard on database courses", () => {
  it("LRN-09 shows each learner's completed modules over the group's courses", async () => {
    open();
    const table = within(await section("Audzēkņi"));
    expect(table.getByRole("columnheader", { name: "Pabeigtie moduļi" })).toBeTruthy();
    const first = table.getByText("ZS-AAA1").closest("tr")!;
    expect(within(first).getByText("3 no 5")).toBeTruthy();
    const second = table.getByText("ZS-BBB2").closest("tr")!;
    expect(within(second).getByText("0 no 5")).toBeTruthy();
  });

  it("LRN-09 shows each learner's progress per course, with the final test where the course has one", async () => {
    open();
    const table = within(await section("Audzēkņi"));
    const first = within(table.getByText("ZS-AAA1").closest("tr")!);
    expect(first.getByText("Pirmā palīdzība: 2 no 2 · noslēguma tests nokārtots")).toBeTruthy();
    expect(first.getByText("Normatīvie akti: 1 no 3")).toBeTruthy();
    const second = within(table.getByText("ZS-BBB2").closest("tr")!);
    expect(second.getByText("Pirmā palīdzība: 0 no 2 · noslēguma tests slēgts")).toBeTruthy();
  });

  it("ANA-07 links a most-missed question through its module to a page an instructor may open", async () => {
    open();
    const missed = within(await section("Visbiežāk nepareizi atbildētie jautājumi"));
    expect(missed.getByText("Kur liek žņaugu?")).toBeTruthy();
    const link = missed.getByRole("link", { name: "Modulis: Asiņošanas apturēšana" });
    expect(link.getAttribute("href")).toBe(`/admin/courses/${AID}`);
    const target = routes.find((route) => route.path === "/admin/courses/:courseId");
    expect(target?.roles).toContain("instructor");
  });

  it("ANA-03 links the most-missed question to its numbers", async () => {
    open();
    const missed = within(await section("Visbiežāk nepareizi atbildētie jautājumi"));
    const link = missed.getByRole("link", { name: "Kur liek žņaugu?" });
    expect(link.getAttribute("href")).toBe(`/question-stats?course=${AID}&question=q-1`);
    const target = routes.find((route) => route.path === "/question-stats");
    expect(target?.roles).toContain("instructor");
  });

  it("ANA-02 lists the group's weak topics by title, with the learners and the misses", async () => {
    open();
    const weak = within(await section("Grupas vājās tēmas"));
    const first = weak.getByText("Žņaugs").closest("li")!;
    expect(within(first).getByText("1 audzēknis · nepareizi 3 no 4 atbildēm")).toBeTruthy();
    const second = weak.getByText("Elpceļu atbrīvošana").closest("li")!;
    expect(within(second).getByText("11 audzēkņu · nepareizi 12 no 30 atbildēm")).toBeTruthy();
    expect(screen.queryByText(/cuf-/)).toBeNull();
  });

  it("says so when the group has no weak topic", async () => {
    stub({ ...BOARD, weak_topics: [] });
    open();
    const weak = within(await section("Grupas vājās tēmas"));
    expect(weak.getByText("Vājo tēmu nav.")).toBeTruthy();
  });

  it("LRN-04 shows the instructor's flag by title with its modules, never the topic key (#76)", async () => {
    open();
    const flags = within(await section("Ieteikums instruktoram"));
    const item = (await flags.findByText("ZS-AAA1")).closest("li")!;
    expect(within(item).getByText("Žņaugs")).toBeTruthy();
    expect(within(item).getByText("Moduļi: Asiņošanas apturēšana, Elpceļi")).toBeTruthy();
    expect(within(item).getByText("Kritiskie jautājumi: 1")).toBeTruthy();
    expect(screen.queryByText(/cuf-/)).toBeNull();
  });

  it("SEC-19 asks core only for the caller's groups, the group's dashboard and grade posts, the flagged learners, and the group's practice levels", async () => {
    open();
    const flags = within(await section("Ieteikums instruktoram"));
    await flags.findByText("ZS-AAA1");
    const paths = [...new Set(auth.get.mock.calls.map(([path]) => path as string))].sort();
    // Since #226 the board also reads the practice level of each of its learners in each of its
    // courses, and the group's floor per course: nothing outside the group. Since #260 the panel
    // of grade return reads the same group's grade posts.
    const levels = BOARD.learners.flatMap((learner) => BOARD.courses.map((course) => `/v1/learners/${learner.id}/courses/${course.id}/level`));
    const floors = BOARD.courses.map((course) => `/v1/groups/g-1/courses/${course.id}/level-floor`);
    expect(paths).toEqual([DASHBOARD_PATH, "/v1/groups", "/v1/groups/g-1/lti/grade-posts?limit=200", FLAGS_PATH, ...levels, ...floors].sort());
  });

  it("links to no lesson page", async () => {
    open();
    const flags = within(await section("Ieteikums instruktoram"));
    await flags.findByText("ZS-AAA1");
    const targets = screen.getAllByRole("link").map((link) => link.getAttribute("href") ?? "");
    expect(targets.filter((href) => href.startsWith("/lessons") || href === "/learn")).toEqual([]);
  });

  it("shows the same board in English", async () => {
    await i18n.changeLanguage("en");
    auth.get.mockImplementation(async (path: string) => {
      if (path === "/v1/groups") return [{ id: "g-1", label: "Grupa Alfa", member_role: "instructor" }];
      if (path === "/v1/groups/g-1/dashboard?lang=en") return BOARD;
      if (path === "/v1/learners/zs-learner-aaa1/recommendations?lang=en") return FLAGS;
      throw new ApiError(404, "not found");
    });
    open();
    const table = within(await section("Learners"));
    const first = within(table.getByText("ZS-AAA1").closest("tr")!);
    expect(first.getByText("3 of 5")).toBeTruthy();
    expect(first.getByText("First aid: 2 of 2 · final test passed")).toBeTruthy();
    const weak = within(await section("The group's weak topics"));
    expect(weak.getByText("11 learners · wrong 12 of 30 answers")).toBeTruthy();
  });
});

describe("grade return to the learning platform (INT-03)", () => {
  const POSTS_PATH = "/v1/groups/g-1/lti/grade-posts?limit=200";
  const post = (over: object) => ({
    id: "p-1",
    attempt_id: "a-1",
    test_id: "t-1",
    learner_id: "zs-learner-aaa1",
    score_percent: 80,
    grading_progress: "FullyGraded",
    state: "sent",
    tries: 1,
    last_tried_at: "2026-12-01T10:00:00Z",
    last_error: null,
    created_at: "2026-12-01T09:59:00Z",
    ...over,
  });

  function withPosts(posts: object[]) {
    const board = auth.get.getMockImplementation()!;
    auth.get.mockImplementation(async (path: string) => (path === POSTS_PATH ? posts : board(path)));
  }

  it("INT-03 shows the instructor a grade that failed to reach the platform", async () => {
    withPosts([
      post({ id: "p-3", learner_id: "zs-learner-bbb2", state: "failed", tries: 6, last_error: "platform_unreachable" }),
      post({ id: "p-2", state: "pending", tries: 0, score_percent: null, grading_progress: "Pending", last_tried_at: null }),
      post({ id: "p-1" }),
    ]);
    open();
    const panel = within(await section("Vērtējumi mācību platformā"));
    expect(panel.getByText("Nodots: 1")).toBeTruthy();
    expect(panel.getByText("Gaida: 1")).toBeTruthy();
    expect(panel.getByText("Neizdevās: 1")).toBeTruthy();
    expect(panel.getByRole("alert").textContent).toContain("neizdevās nodot platformai");
    const rows = panel.getAllByRole("row").slice(1);
    expect(rows).toHaveLength(2); // a sent grade needs no row
    expect(within(rows[0]).getByText("ZS-BBB2")).toBeTruthy();
    expect(within(rows[0]).getByText("80 %")).toBeTruthy();
    expect(within(rows[0]).getByText("Neizdevās")).toBeTruthy();
    expect(within(rows[0]).getByText("6")).toBeTruthy();
    expect(within(rows[0]).getByText("Platforma nav sasniedzama")).toBeTruthy();
    expect(within(rows[1]).getByText("Gaida vērtējumu")).toBeTruthy();
    expect(within(rows[1]).getByText("Gaida nodošanu")).toBeTruthy();
  });

  it("INT-03 raises no alarm when every grade arrived", async () => {
    withPosts([post({})]);
    open();
    const panel = within(await section("Vērtējumi mācību platformā"));
    expect(panel.getByText("Neizdevās: 0")).toBeTruthy();
    expect(panel.queryByRole("alert")).toBeNull();
    expect(panel.queryByRole("table")).toBeNull();
  });

  it("INT-03 shows nothing for a group that no platform course maps to", async () => {
    withPosts([]);
    open();
    await section("Audzēkņi");
    expect(screen.queryByRole("heading", { name: "Vērtējumi mācību platformā" })).toBeNull();
  });
});
