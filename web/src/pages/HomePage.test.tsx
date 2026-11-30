// The learner's Home against a stubbed core. It reads database courses only (ADR-0015): the catalog,
// the progress of each course, and the learner's own recommendation. Any other path fails the test,
// so a call to a retired lesson route shows up here. And Latvian counts of 10 to 20 must not read as
// "none": Latvian's "zero" plural form covers them.
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { LearnerRecommendation, ModuleRef } from "../dashboard/types";
import i18n from "../i18n";
import { routes } from "../routes";
import HomePage from "./HomePage";

const core = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => ({ hasRole: (role: string) => role === "learner" }) }));
vi.mock("../ui/Topo", () => ({ default: () => null })); // a canvas, which jsdom lacks
vi.mock("../auth/useCoreGet", () => ({
  useCoreGet: (path: string) => core.get(path),
}));

const ready = <T,>(data: T) => ({ state: "ready" as const, data });

const COURSES = [
  { id: "course-1", title: { lv: "Pirmā palīdzība", en: "First aid" }, module_count: 3 },
  { id: "course-2", title: { lv: "Normatīvie akti", en: "Legislation" }, module_count: 16 },
];

const MODULE: ModuleRef = { id: "module-7", course_id: "course-1", title: "Asiņošanas apturēšana" };

function recommendation(over: Partial<LearnerRecommendation> = {}): LearnerRecommendation {
  return {
    audience: "learner",
    effect: "suggestion_only",
    learner_id: "zs-learner1",
    generated_at: "2026-11-30T09:00:00Z",
    threshold: 2,
    weak_topics: [],
    review_modules: [],
    automatic_sequence_change: "off",
    ...over,
  };
}

const WEAK = recommendation({
  weak_topics: [{ topic: "cuf-tourniquet", title: "Žņaugs", misses: 2, answers: 3, modules: [MODULE], recommended_module: MODULE }],
  review_modules: [MODULE],
});

function stub(catalog: unknown, rec: unknown = ready(recommendation())) {
  core.get.mockImplementation((path: string) => {
    if (path === "/v1/me/recommendations?lang=lv") return rec;
    if (path === "/v1/catalog/courses") return catalog;
    if (path === "/v1/courses/course-1/progress") return ready({ modules_completed: 2, modules_total: 3 });
    if (path === "/v1/courses/course-2/progress") return { state: "loading" };
    throw new Error(`unexpected ${path}`);
  });
}

function show() {
  render(
    <MemoryRouter>
      <HomePage />
    </MemoryRouter>,
  );
}

beforeEach(async () => {
  core.get.mockReset();
  await i18n.changeLanguage("lv");
});
afterEach(cleanup);

describe("learner Home leads to courses", () => {
  it("opens the catalog from the status block", () => {
    stub(ready(COURSES));
    show();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Jūsu kursi ir gatavi");
    const link = screen.getByRole("link", { name: /Atvērt kursus/ }) as HTMLAnchorElement;
    expect(link.getAttribute("href")).toBe("/courses");
    expect(screen.queryByText("Mācību saturs vēl nav apstiprināts")).toBeNull();
  });

  it("LRN-09 links each course of the catalog to its page, with the modules completed", () => {
    stub(ready(COURSES));
    show();
    const first = screen.getByRole("link", { name: /Pirmā palīdzība/ });
    expect(first.getAttribute("href")).toBe("/courses/course-1");
    expect(within(first).getByText("2 no 3 moduļiem pabeigti")).toBeTruthy();
    // Progress still loading: the row shows the size of the course and stays a link.
    const second = screen.getByRole("link", { name: /Normatīvie akti/ });
    expect(second.getAttribute("href")).toBe("/courses/course-2");
    expect(within(second).getByText("16 moduļu")).toBeTruthy();
  });

  it("reads only the catalog, course progress, and the learner's recommendation", () => {
    stub(ready(COURSES));
    show();
    const paths = [...new Set(core.get.mock.calls.map(([path]) => path as string))].sort();
    expect(paths).toEqual([
      "/v1/catalog/courses",
      "/v1/courses/course-1/progress",
      "/v1/courses/course-2/progress",
      "/v1/me/recommendations?lang=lv",
    ]);
  });

  it("links to no lesson page and not to the retired learn page", () => {
    stub(ready(COURSES), ready(WEAK));
    show();
    const targets = screen.getAllByRole("link").map((link) => link.getAttribute("href") ?? "");
    expect(targets.filter((href) => href.startsWith("/lessons") || href === "/learn")).toEqual([]);
  });

  it("says nothing is approved when the learner has no course", () => {
    stub(ready([]));
    show();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Mācību saturs vēl nav apstiprināts");
    expect(screen.getByText("Kursi parādās, kad instruktors tos ir publicējis jūsu grupai.")).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Atvērt kursus/ })).toBeNull();
  });

  it("claims neither a course nor its absence while the catalog is still loading", () => {
    stub({ state: "loading" });
    show();
    expect(screen.getByText("Ielādē…")).toBeTruthy();
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
    expect(screen.queryByRole("link", { name: /Atvērt kursus/ })).toBeNull();
  });

  it("says so when the catalog fails", () => {
    stub({ state: "error" });
    show();
    expect(screen.getByRole("alert").textContent).toBe("Radās kļūda. Mēģiniet vēlreiz.");
  });
});

describe("learner Home shows the learner's recommendation", () => {
  it("LRN-03 shows a weak topic by its title, never by its key (#76)", () => {
    stub(ready(COURSES), ready(WEAK));
    show();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Jāatkārto 1 tēma");
    expect(screen.getByText("Žņaugs")).toBeTruthy();
    expect(screen.queryByText(/cuf-tourniquet/)).toBeNull();
  });

  it("LRN-04 links a weak topic to the recommended module, which the learner may open", () => {
    stub(ready(COURSES), ready(WEAK));
    show();
    const link = screen.getByRole("link", { name: /Žņaugs/ });
    expect(link.getAttribute("href")).toBe("/modules/module-7");
    expect(within(link).getByText(/nepareizi 2 no 3 atbildēm · Asiņošanas apturēšana/)).toBeTruthy();
    const target = routes.find((route) => route.path === "/modules/:moduleId");
    expect(target?.roles).toContain("learner");
  });

  it("still leads to the courses when the recommendation fails to load", () => {
    stub(ready(COURSES), { state: "error" });
    show();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Jūsu kursi ir gatavi");
    expect(screen.getByRole("link", { name: /Pirmā palīdzība/ })).toBeTruthy();
  });
});

describe("Latvian plurals", () => {
  it.each([
    [1, "1 modulis"],
    [2, "2 moduļi"],
    [10, "10 moduļu"],
    [16, "16 moduļu"],
    [21, "21 modulis"],
  ])("a course of %i modules reads %s, never 'none'", (count, text) => {
    expect(i18n.t("courses.moduleCount", { count, lng: "lv" })).toBe(text);
  });

  it("says none only for zero modules", () => {
    expect(i18n.t("courses.moduleCount", { count: 0, lng: "lv" })).toBe("0 moduļu");
  });
});

describe("routes", () => {
  it("holds no lesson page and no learn page", () => {
    const paths = routes.map((route) => route.path);
    expect(paths.filter((path) => path.startsWith("/lessons") || path === "/learn")).toEqual([]);
  });

  it("keeps every course and module page of the learner", () => {
    const paths = routes.filter((route) => route.roles !== "any" && route.roles.includes("learner")).map((route) => route.path);
    expect(paths).toEqual(expect.arrayContaining(["/courses", "/courses/:courseId", "/modules/:moduleId", "/modules/:moduleId/test"]));
  });

  it("keeps Scenarios out of the learner's tab bar", () => {
    const tabs = routes.filter((route) => route.tab).map((route) => route.path);
    expect(tabs).not.toContain("/scenarios");
    expect(routes.some((route) => route.path === "/scenarios")).toBe(true);
  });
});
