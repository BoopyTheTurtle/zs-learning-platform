// AUT-03, CNT-03, CNT-04, ADR-0011, PRN-07 (#243): a learner reads the approved summary and key terms
// of a module in both locales; an instructor asks for a draft; a content owner approves it. Core is
// faked: no network.
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../auth/api";
import SummaryPanel from "../courseadmin/SummaryPanel";
import i18n from "../i18n";
import ModulePage from "./ModulePage";

const auth = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), post: vi.fn(), patch: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../knowledge/PageViewer", () => ({ default: () => null }));
vi.mock("../knowledge/AskAboutSlide", () => ({ default: () => null }));

const MODULE = "a0000000-0000-4000-8000-000000000001";
const MODULE_DATA = {
  id: MODULE,
  course_id: "c-1",
  position: 1,
  title: { lv: "Pirmā palīdzība", en: "First aid" },
  outcomes: null,
  document_id: "d-1",
  version_id: "v-1",
  page_count: 3,
  first_page: null,
  last_page: null,
  test_id: "t-1",
};
const SOURCE = { document_id: "d-1", version_id: "v-1" };

function summaryFor(lang: string, quotesOnly = false) {
  return {
    module_id: MODULE,
    version: 1,
    approved_at: "2026-12-02T09:00:00Z",
    sentences: [
      {
        text: quotesOnly ? null : lang === "en" ? "Assess the scene." : "Novērtē vidi.",
        quote: "Vide ir jānovērtē pirms katras darbības.",
        source: { ...SOURCE, page: 1 },
      },
    ],
    terms: [
      {
        term: lang === "en" ? "Casualty" : "Cietušais",
        definition: quotesOnly ? null : lang === "en" ? "A person who needs help." : "Persona, kurai vajag palīdzību.",
        quote: "Pasaki, kur atrodas cietušais.",
        source: { ...SOURCE, page: 2 },
      },
    ],
  };
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={[`/modules/${MODULE}`]}>
      <Routes>
        <Route path="/modules/:moduleId" element={<ModulePage />} />
      </Routes>
    </MemoryRouter>,
  );
}

function answer(summary: (lang: string) => object | null) {
  auth.get.mockImplementation(async (path: string) => {
    if (path === `/v1/modules/${MODULE}`) return MODULE_DATA;
    if (path === "/v1/courses/c-1/progress") return { modules: [] };
    if (path.startsWith(`/v1/modules/${MODULE}/summary`)) {
      const lang = new URL(path, "http://x").searchParams.get("lang") ?? "lv";
      const body = summary(lang);
      if (body === null) throw Object.assign(new Error("not found"), { status: 404 });
      return body;
    }
    throw Object.assign(new Error("not found"), { status: 404 });
  });
}

beforeEach(async () => {
  await i18n.changeLanguage("lv");
  auth.put.mockResolvedValue({ module_id: MODULE, slides_viewed: 0, slide_count: 3, test: {} });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("the approved summary on the module page", () => {
  it("AUT-03 shows the summary and key terms in Latvian", async () => {
    answer((lang) => summaryFor(lang));
    renderPage();
    expect(await screen.findByText("Novērtē vidi.")).toBeTruthy();
    expect(screen.getByText("Kopsavilkums")).toBeTruthy();
    expect(screen.getByText("Cietušais")).toBeTruthy();
    expect(screen.getByText("Persona, kurai vajag palīdzību.")).toBeTruthy();
  });

  it("AUT-03 shows it in English when the page is English", async () => {
    await i18n.changeLanguage("en");
    answer((lang) => summaryFor(lang));
    renderPage();
    expect(await screen.findByText("Assess the scene.")).toBeTruthy();
    expect(screen.getByText("Casualty")).toBeTruthy();
    expect(screen.getByText("Key terms")).toBeTruthy();
  });

  it("CNT-03 shows no summary section while core has no approved summary", async () => {
    answer(() => null);
    renderPage();
    await screen.findByRole("heading", { name: "Pirmā palīdzība" });
    await waitFor(() => expect(auth.get).toHaveBeenCalledWith(expect.stringContaining("/summary")));
    expect(screen.queryByText("Kopsavilkums")).toBeNull();
  });

  it("ADR-0011 shows the quotes themselves when the sentences carry no model text", async () => {
    answer((lang) => summaryFor(lang, true));
    renderPage();
    expect(await screen.findByText(/Vide ir jānovērtē pirms katras darbības\./)).toBeTruthy();
    expect(screen.getByText(/Pasaki, kur atrodas cietušais\./)).toBeTruthy();
  });
});

describe("drafting and approving a summary", () => {
  const proposal = {
    id: "p-1",
    kind: "module_summary",
    status: "draft",
    origin: "ai",
    proposed_by: "service:drafter",
    target_id: "s-1",
    course_id: "c-1",
    module_id: MODULE,
    created_at: "2026-12-02T09:00:00Z",
    summary: {
      id: "s-1",
      module_id: MODULE,
      version: 1,
      status: "draft",
      origin: "ai",
      proposal_id: "p-1",
      sentences: [{ text: { lv: "Novērtē vidi.", en: "" }, quote: "Vide ir jānovērtē pirms katras darbības.", page: 1 }],
      terms: [],
    },
  };

  beforeEach(() => {
    auth.get.mockImplementation(async (path: string) => {
      if (path.startsWith("/v1/proposals")) return [];
      throw new Error("unexpected");
    });
  });

  it("PRN-07 lets an instructor ask for a draft but not decide on it", async () => {
    const user = userEvent.setup();
    auth.post.mockImplementation(async () => {
      auth.get.mockImplementation(async () => [proposal]);
      return { proposal, rejected: [], pages_sent: [{ first: 1, last: 3 }], generation: {} };
    });
    render(<SummaryPanel module={MODULE_DATA} canDecide={false} />);
    await user.click(screen.getByRole("button", { name: "Sagatavot kopsavilkumu" }));
    expect(await screen.findByText("Novērtē vidi.")).toBeTruthy();
    expect(auth.post).toHaveBeenCalledWith(`/v1/modules/${MODULE}/summary-drafts`);
    expect(screen.getByText(/Vide ir jānovērtē pirms katras darbības\./)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Apstiprināt" })).toBeNull();
  });

  it("CNT-03 lets a content owner approve the draft through its proposal", async () => {
    const user = userEvent.setup();
    auth.get.mockImplementation(async () => [proposal]);
    auth.post.mockResolvedValue({});
    render(<SummaryPanel module={MODULE_DATA} canDecide />);
    await user.click(await screen.findByRole("button", { name: "Apstiprināt" }));
    await waitFor(() => expect(auth.post).toHaveBeenCalledWith("/v1/proposals/p-1/approve", {}));
    expect(await screen.findByText(/apmācāmie to redz/)).toBeTruthy();
  });

  it("CNT-04 lets a content owner edit a sentence and discard a draft", async () => {
    const user = userEvent.setup();
    auth.get.mockImplementation(async () => [proposal]);
    auth.patch.mockResolvedValue({});
    auth.post.mockResolvedValue({});
    render(<SummaryPanel module={MODULE_DATA} canDecide />);
    await user.click(await screen.findByRole("button", { name: "Labot" }));
    const box = screen.getByRole("textbox", { name: "1. teikums" });
    await user.clear(box);
    await user.type(box, "Jauns teikums.");
    await user.click(screen.getByRole("button", { name: "Saglabāt" }));
    await waitFor(() =>
      expect(auth.patch).toHaveBeenCalledWith("/v1/module-summaries/s-1", {
        sentences: [{ text: { lv: "Jauns teikums.", en: "" }, quote: "Vide ir jānovērtē pirms katras darbības.", page: 1 }],
      }),
    );
    await user.click(await screen.findByRole("button", { name: "Atmest" }));
    await waitFor(() => expect(auth.post).toHaveBeenCalledWith("/v1/proposals/p-1/reject", {}));
  });

  it.each([
    [403, "deck_not_readable", /neļauj jums lasīt šī moduļa dokumenta tekstu/],
    [422, "deck_empty", /nav teksta, no kā sagatavot/],
  ])("AUT-03, DOC-06: a deck core could not read names the cause (%i %s, #341)", async (status, code, words) => {
    const user = userEvent.setup();
    auth.post.mockRejectedValueOnce(new ApiError(status, "refused", { code, detail: "deck" }));
    render(<SummaryPanel module={MODULE_DATA} canDecide={false} />);
    await user.click(screen.getByRole("button", { name: "Sagatavot kopsavilkumu" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(words);
  });

  it("AUT-03 says when nothing passed the check", async () => {
    const user = userEvent.setup();
    auth.post.mockResolvedValue({
      proposal: null,
      rejected: [{ item: "sentence", code: "quote_not_found", page: 2, text: "Izdomāts teikums." }],
      pages_sent: [{ first: 1, last: 3 }],
      generation: {},
    });
    render(<SummaryPanel module={MODULE_DATA} canDecide={false} />);
    await user.click(screen.getByRole("button", { name: "Sagatavot kopsavilkumu" }));
    expect(await screen.findByText(/Nekas neizturēja pārbaudi/)).toBeTruthy();
    expect(screen.getByText("Citāta lapā nav")).toBeTruthy();
  });
});
