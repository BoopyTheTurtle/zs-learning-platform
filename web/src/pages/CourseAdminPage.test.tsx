// The course admin list: every course including drafts, with status, module count, and groups.
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "../i18n";
import { ApiError } from "../auth/api";
import CourseAdminPage from "./CourseAdminPage";

// `hasRole` answers nothing here: the list is read as a content owner, who gets no create button.
const auth = vi.hoisted(() => ({ get: vi.fn(), hasRole: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));

const COURSES = [
  { id: "c-1", title: { lv: "Pirmais kurss", en: "First course" }, safety_critical: true, status: "draft", module_count: 16, group_ids: [], updated_at: "2026-10-29T10:00:00Z" },
  { id: "c-2", title: { lv: "Otrais kurss", en: "Second course" }, safety_critical: false, status: "published", module_count: 1, group_ids: ["g-1", "g-9"], updated_at: "2026-10-28T10:00:00Z" },
];

beforeEach(() => {
  auth.get.mockImplementation(async (path: string) => {
    if (path === "/v1/catalog/courses") return COURSES;
    if (path === "/v1/groups") return [{ id: "g-1", label: "Grupa Alfa", member_role: "instructor" }];
    throw new ApiError(404, "not found");
  });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function open() {
  render(
    <MemoryRouter>
      <CourseAdminPage />
    </MemoryRouter>,
  );
}

describe("course admin list", () => {
  it("lists drafts and published courses with status, module count, and group labels", async () => {
    open();
    const draft = (await screen.findByRole("link", { name: "Pirmais kurss" })).closest("tr")!;
    expect(within(draft).getByText("Melnraksts")).toBeTruthy();
    expect(within(draft).getByText("16 moduļu")).toBeTruthy();
    expect(within(draft).getByText("Nav piešķirts nevienai grupai")).toBeTruthy();
    const published = screen.getByRole("link", { name: "Otrais kurss" }).closest("tr")!;
    expect(within(published).getByText("Publicēts")).toBeTruthy();
    expect(within(published).getByText("1 modulis")).toBeTruthy();
    // A group the caller cannot name shows by its ID.
    expect(within(published).getByText("Grupa Alfa, g-9")).toBeTruthy();
  });

  it("links each course to its detail page", async () => {
    open();
    expect((await screen.findByRole("link", { name: "Pirmais kurss" })).getAttribute("href")).toBe("/admin/courses/c-1");
  });

  it("asks the catalog, which shows staff the drafts", async () => {
    open();
    await screen.findByRole("link", { name: "Pirmais kurss" });
    expect(auth.get).toHaveBeenCalledWith("/v1/catalog/courses");
  });

  it("still lists the courses when the group labels fail to load", async () => {
    auth.get.mockImplementation(async (path: string) => {
      if (path === "/v1/catalog/courses") return COURSES;
      throw new ApiError(500, "boom");
    });
    open();
    expect(await screen.findByText("g-1, g-9")).toBeTruthy();
  });

  it("says so when there are none, and when the list fails", async () => {
    auth.get.mockImplementation(async (path: string) => (path === "/v1/catalog/courses" ? [] : []));
    open();
    expect(await screen.findByText("Kursu vēl nav.")).toBeTruthy();
    cleanup();
    auth.get.mockRejectedValue(new ApiError(500, "boom"));
    open();
    expect((await screen.findByRole("alert")).textContent).toMatch(/neizdevās ielādēt/);
  });
});
