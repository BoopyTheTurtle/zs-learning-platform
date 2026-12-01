// The practice level (#226): the learner sees and sets it on the practice page; an instructor sets
// a learner's level and a group floor on the dashboard (LRN-01, LRN-05). The level steers practice
// only (PRN-07). Core is faked: no network.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import { ApiError } from "../auth/api";
import type { GroupLevelFloor, LearnerLevel } from "../courses/types";
import type { GroupDashboard } from "../dashboard/types";
import type { TestAttempt } from "../moduletest/types";
import DashboardPage from "./DashboardPage";
import PracticePage from "./PracticePage";

const auth = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../knowledge/PageViewer", () => ({ default: () => <div data-testid="viewer" /> }));

const COURSE = "c0000000-0000-4000-8000-000000000001";
const MODULE = "a0000000-0000-4000-8000-000000000001";
const ATTEMPT = "b0000000-0000-4000-8000-000000000001";
const LEARNER = "zs-learner-aaa1";
const LEVEL_PATH = `/v1/courses/${COURSE}/level`;
const LEARNER_LEVEL_PATH = `/v1/learners/${LEARNER}/courses/${COURSE}/level`;
const FLOOR_PATH = `/v1/groups/g-1/courses/${COURSE}/level-floor`;

const QUESTION = { id: "q-1", version: 1, type: "single" as const, text: "Kam sargs ziņo?", options: [{ id: "a", text: "Dežūrdaļai" }, { id: "b", text: "Nevienam" }], reason: "your_level" as const, level: 1 };

const ATTEMPT_JSON: TestAttempt = {
  id: ATTEMPT,
  test_id: null,
  kind: "practice",
  module_id: MODULE,
  course_id: COURSE,
  number: 1,
  state: "open",
  attempts_left: null,
  questions: [QUESTION],
  practice_answers: [],
};

const BOARD: GroupDashboard = {
  group: { id: "g-1", label: "Grupa Alfa" },
  generated_at: "2026-12-01T09:00:00Z",
  courses: [{ id: COURSE, title: { lv: "Sardzes kurss", en: "Guard course" }, modules_total: 2, has_final_test: false }],
  summary: { learners: 1, answers: 0, misses: 0, last_answer_at: null },
  weak_topics: [],
  most_missed: [],
  learners: [
    {
      id: LEARNER,
      modules_completed: 0,
      modules_total: 2,
      courses: [{ course_id: COURSE, learner_id: LEARNER, modules: [], final_test: null, modules_completed: 0, modules_total: 2, rule_complete: false }],
      answers: 0,
      misses: 0,
      last_answer_at: null,
      weak_topics: [],
    },
  ],
};

let level: LearnerLevel;
let floor: GroupLevelFloor;
let refuse: string | null;

function own(over: Partial<LearnerLevel> = {}): LearnerLevel {
  return {
    course_id: COURSE,
    learner_id: LEARNER,
    level: 1,
    source: "default",
    own_level: 1,
    instructor_level: null,
    instructor_set_by: null,
    group_floor: null,
    locked: false,
    updated_at: null,
    ...over,
  };
}

beforeEach(() => {
  level = own();
  floor = { group_id: "g-1", course_id: COURSE, level: null, set_by: null, set_at: null };
  refuse = null;
  auth.get.mockImplementation(async (path: string) => {
    if (path === LEVEL_PATH || path === LEARNER_LEVEL_PATH) return level;
    if (path === FLOOR_PATH) return floor;
    if (path === "/v1/groups") return [{ id: "g-1", label: "Grupa Alfa", member_role: "instructor" }];
    if (path === "/v1/groups/g-1/dashboard?lang=lv") return BOARD;
    if (path.startsWith(`/v1/test-attempts/${ATTEMPT}`)) return ATTEMPT_JSON;
    throw new ApiError(404, "not found");
  });
  auth.post.mockImplementation(async (path: string) => {
    if (path.startsWith(`/v1/modules/${MODULE}/practice-attempts`)) return ATTEMPT_JSON;
    throw new ApiError(404, "not found");
  });
  auth.put.mockImplementation(async (path: string, body: { level: number }) => {
    if (path === LEVEL_PATH) {
      if (refuse) throw new ApiError(409, "refused", { code: refuse });
      level = own({ level: body.level, own_level: body.level, source: "learner" });
      return level;
    }
    if (path === LEARNER_LEVEL_PATH) {
      level = own({ level: body.level, instructor_level: body.level, instructor_set_by: "zs-inst", source: "instructor", locked: true });
      return level;
    }
    if (path === FLOOR_PATH) {
      floor = { ...floor, level: body.level, set_by: "zs-inst", set_at: "2026-12-01T09:00:00Z" };
      return floor;
    }
    throw new ApiError(404, "not found");
  });
  auth.del.mockImplementation(async (path: string) => {
    if (path === LEARNER_LEVEL_PATH) level = own();
    if (path === FLOOR_PATH) floor = { ...floor, level: null, set_by: null, set_at: null };
  });
  window.scrollTo = vi.fn();
});

afterEach(async () => {
  cleanup();
  vi.clearAllMocks();
  await i18n.changeLanguage("lv");
});

function practice() {
  render(
    <MemoryRouter initialEntries={[`/modules/${MODULE}/practice`]}>
      <Routes>
        <Route path="/modules/:moduleId/practice" element={<PracticePage />} />
      </Routes>
    </MemoryRouter>,
  );
}

function dashboard() {
  render(
    <MemoryRouter>
      <DashboardPage />
    </MemoryRouter>,
  );
}

describe("the learner's level on the practice page (LRN-01, LRN-05)", () => {
  it("LRN-01 shows the level and says that it steers practice only", async () => {
    practice();
    const select = (await screen.findByLabelText("Jūsu līmenis")) as HTMLSelectElement;
    await waitFor(() => expect(select.value).toBe("1"));
    expect(select.disabled).toBe(false);
    expect(screen.getByText(/Līmenis nosaka tikai treniņa jautājumus/)).toBeTruthy();
  });

  it("LRN-05 the learner sets their own level", async () => {
    const user = userEvent.setup();
    practice();
    const select = (await screen.findByLabelText("Jūsu līmenis")) as HTMLSelectElement;
    await waitFor(() => expect(select.disabled).toBe(false));
    await user.selectOptions(select, "3");
    expect(auth.put).toHaveBeenCalledWith(LEVEL_PATH, { level: 3 });
    await waitFor(() => expect(select.value).toBe("3"));
    expect(screen.getByText(/Jaunais līmenis attiecas uz nākamo treniņu/)).toBeTruthy();
  });

  it("LRN-05 an instructor's value locks the level and the page says so", async () => {
    level = own({ level: 2, instructor_level: 2, instructor_set_by: "zs-inst", source: "instructor", locked: true });
    practice();
    const select = (await screen.findByLabelText("Jūsu līmenis")) as HTMLSelectElement;
    await waitFor(() => expect(select.value).toBe("2"));
    expect(select.disabled).toBe(true);
    expect(screen.getByText(/Līmeni ir noteicis instruktors/)).toBeTruthy();
  });

  it("LRN-05 says so when the level is below the floor of the group", async () => {
    level = own({ level: 2, group_floor: 2, source: "group_floor" });
    refuse = "below_floor";
    const user = userEvent.setup();
    practice();
    const select = (await screen.findByLabelText("Jūsu līmenis")) as HTMLSelectElement;
    await waitFor(() => expect(select.value).toBe("2"));
    expect(screen.getByText(/Jūsu grupai noteikts zemākais līmenis: 2/)).toBeTruthy();
    await user.selectOptions(select, "1");
    expect((await screen.findByRole("alert")).textContent).toContain("zemāks par jūsu grupai noteikto");
    expect(select.value).toBe("2");
  });
});

describe("the instructor's controls on the dashboard (LRN-05, PRN-07)", () => {
  it("LRN-05 the instructor sets a learner's level and clears it", async () => {
    const user = userEvent.setup();
    dashboard();
    const select = (await screen.findByLabelText("Treniņa līmenis: ZS-AAA1, Sardzes kurss")) as HTMLSelectElement;
    await waitFor(() => expect(select.disabled).toBe(false));
    expect(within(select).getByRole("option", { name: "Pēc noteikuma (1. līmenis)" })).toBeTruthy();

    await user.selectOptions(select, "3");
    expect(auth.put).toHaveBeenCalledWith(LEARNER_LEVEL_PATH, { level: 3 });
    await waitFor(() => expect(select.value).toBe("3"));

    await user.selectOptions(select, "");
    expect(auth.del).toHaveBeenCalledWith(LEARNER_LEVEL_PATH);
    await waitFor(() => expect(select.value).toBe(""));
  });

  it("LRN-05 the instructor sets a floor for the group and clears it", async () => {
    const user = userEvent.setup();
    dashboard();
    const select = (await screen.findByLabelText("Zemākais treniņa līmenis grupai: Sardzes kurss")) as HTMLSelectElement;
    await waitFor(() => expect(select.disabled).toBe(false));
    expect(select.value).toBe("");

    await user.selectOptions(select, "2");
    expect(auth.put).toHaveBeenCalledWith(FLOOR_PATH, { level: 2 });
    await waitFor(() => expect(select.value).toBe("2"));

    await user.selectOptions(select, "");
    expect(auth.del).toHaveBeenCalledWith(FLOOR_PATH);
    await waitFor(() => expect(select.value).toBe(""));
  });

  it("PRN-07 says that the level changes practice only", async () => {
    dashboard();
    expect(await screen.findByText(/Līmenis maina tikai treniņa jautājumus/)).toBeTruthy();
  });
});
