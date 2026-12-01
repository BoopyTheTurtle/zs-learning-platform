// CNT-01, LRN-09, ADR-0015 (#241): a module covers a page range of its document. The learner's viewer
// shows its pages only and slide progress counts them; the instructor sets the range when adding a
// module. Core and the document service are faked: no network.
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import AddModulePanel from "../courseadmin/AddModulePanel";
import { pageRange } from "../courseadmin/logic";
import i18n from "../i18n";
import PageViewer from "../knowledge/PageViewer";
import ModulePage from "./ModulePage";

const auth = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), post: vi.fn(), knowledge: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../knowledge/useKnowledgeGet", () => ({
  useKnowledgeGet: () => ({ state: "ready", data: { page_count: 10, document_title: "Garš dokuments" } }),
}));
vi.mock("../knowledge/useKnowledgeBlob", () => ({ useKnowledgeBlob: () => ({ state: "loading" }) }));
vi.mock("../knowledge/AskAboutSlide", () => ({ default: () => null }));
vi.mock("../reports/ReportProblem", () => ({ default: () => null }));

const MODULE = "a0000000-0000-4000-8000-000000000001";

const RANGED = {
  id: MODULE,
  course_id: "c-1",
  position: 1,
  title: { lv: "Otrā daļa", en: "Part two" },
  outcomes: null,
  document_id: "d-1",
  version_id: "v-1",
  page_count: 10,
  first_page: 4,
  last_page: 6,
  test_id: "t-1",
};

beforeEach(async () => {
  await i18n.changeLanguage("lv");
  auth.get.mockImplementation(async (path: string) => {
    if (path === `/v1/modules/${MODULE}`) return RANGED;
    if (path === "/v1/courses/c-1/progress") return { modules: [] };
    throw Object.assign(new Error("not found"), { status: 404 });
  });
  auth.put.mockResolvedValue({ module_id: MODULE, slides_viewed: 1, slide_count: 3, test: {} });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.useRealTimers();
});

describe("the page range a module covers (#241)", () => {
  it("CNT-01 reads a typed range: both pages or neither", () => {
    expect(pageRange("", "")).toBeNull();
    expect(pageRange("4", "6")).toEqual({ first_page: 4, last_page: 6 });
    expect(pageRange("4", "")).toBe("bad");
    expect(pageRange("6", "4")).toBe("bad");
    expect(pageRange("0", "2")).toBe("bad");
    expect(pageRange("1.5", "2")).toBe("bad");
  });

  it("LRN-09 shows a module's own pages and stops at its last page", async () => {
    const user = userEvent.setup();
    const change = vi.fn();
    render(<PageViewer versionId="v-1" page={6} onPageChange={change} firstPage={4} lastPage={6} />);
    expect(screen.getByTestId("viewer-position").textContent).toBe("3. lapa no 3");
    expect((screen.getByRole("button", { name: /Nākamā/ }) as HTMLButtonElement).disabled).toBe(true);
    await user.click(screen.getByRole("button", { name: /Iepriekšējā/ }));
    expect(change).toHaveBeenCalledWith(5);
  });

  it("LRN-09 does not step before the first page of the range", () => {
    render(<PageViewer versionId="v-1" page={1} onPageChange={vi.fn()} firstPage={4} lastPage={6} />);
    expect(screen.getByTestId("viewer-position").textContent).toBe("1. lapa no 3");
    expect((screen.getByRole("button", { name: /Iepriekšējā/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("LRN-09 opens a ranged module on its first page and reports that slide", async () => {
    render(
      <MemoryRouter initialEntries={[`/modules/${MODULE}`]}>
        <Routes>
          <Route path="/modules/:moduleId" element={<ModulePage />} />
        </Routes>
      </MemoryRouter>,
    );
    await waitFor(() => expect(auth.put).toHaveBeenCalledWith(`/v1/modules/${MODULE}/viewed-slides/4`, undefined), { timeout: 3000 });
    expect(auth.put).not.toHaveBeenCalledWith(`/v1/modules/${MODULE}/viewed-slides/1`, undefined);
  });
});

describe("adding a module with a page range (CNT-01, #241)", () => {
  async function open() {
    const user = userEvent.setup();
    auth.knowledge.mockResolvedValue([
      { id: "d-1", title: "Garš dokuments", latest_version: { status: "published", version_number: 1 } },
    ]);
    auth.post.mockResolvedValue({ ...RANGED });
    render(<AddModulePanel courseId="c-1" documentId="d-1" onAdded={vi.fn()} />);
    await screen.findByLabelText("Dokuments");
    await waitFor(() => expect((screen.getByLabelText("Dokuments") as HTMLSelectElement).value).toBe("d-1"));
    return user;
  }

  it("CNT-01 sends the first and last page with the module", async () => {
    const user = await open();
    await user.type(screen.getByLabelText("Pirmā lapa"), "4");
    await user.type(screen.getByLabelText("Pēdējā lapa"), "6");
    await user.click(screen.getByRole("button", { name: "Pievienot moduli" }));
    await waitFor(() => expect(auth.post).toHaveBeenCalled());
    expect(auth.post.mock.calls[0][1]).toMatchObject({ document_id: "d-1", first_page: 4, last_page: 6 });
  });

  it("CNT-01 sends no pages when the fields stay empty", async () => {
    const user = await open();
    await user.click(screen.getByRole("button", { name: "Pievienot moduli" }));
    await waitFor(() => expect(auth.post).toHaveBeenCalled());
    expect(auth.post.mock.calls[0][1]).not.toHaveProperty("first_page");
  });

  it("CNT-01 refuses one page without the other and does not post", async () => {
    const user = await open();
    await user.type(screen.getByLabelText("Pirmā lapa"), "4");
    await user.click(screen.getByRole("button", { name: "Pievienot moduli" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/Norādiet abas lapas/);
    expect(auth.post).not.toHaveBeenCalled();
  });
});
