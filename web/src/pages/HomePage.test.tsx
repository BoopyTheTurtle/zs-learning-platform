// The learner's Home (QA pass 2026-10-31): with no lessons, a published course is still content, so
// Home points to it instead of saying nothing is approved. And Latvian counts of 10 to 20 must not
// read as "none": Latvian's "zero" plural form covers them.
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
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

function stub(catalog: unknown) {
  core.get.mockImplementation((path: string) => {
    if (path.startsWith("/v1/me/progress")) return ready({ lessons: [], next_lesson_id: null });
    if (path.startsWith("/v1/me/recommendations")) return ready({ weak_topics: [] });
    if (path === "/v1/courses") return ready({ courses: [] });
    if (path === "/v1/catalog/courses") return catalog;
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

describe("learner Home with no lessons", () => {
  it("points to the published course instead of saying nothing is approved", () => {
    stub(ready([{ id: "course-1" }]));
    show();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Jūsu kursi ir gatavi");
    const link = screen.getByRole("link", { name: /Atvērt kursus/ }) as HTMLAnchorElement;
    expect(link.getAttribute("href")).toBe("/courses");
    expect(screen.queryByText("Mācību saturs vēl nav apstiprināts")).toBeNull();
  });

  it("still says nothing is approved when there is no course either", () => {
    stub(ready([]));
    show();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Mācību saturs vēl nav apstiprināts");
    expect(screen.queryByRole("link", { name: /Atvērt kursus/ })).toBeNull();
  });

  it("does not claim a course exists while the catalog is still loading", () => {
    stub({ state: "loading" });
    show();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Mācību saturs vēl nav apstiprināts");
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

describe("parked pages", () => {
  it("keeps Scenarios out of the learner's tab bar", () => {
    const tabs = routes.filter((route) => route.tab).map((route) => route.path);
    expect(tabs).not.toContain("/scenarios");
    expect(routes.some((route) => route.path === "/scenarios")).toBe(true);
  });
});
