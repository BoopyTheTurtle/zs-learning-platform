// AST-07: the search page against a service whose results lack `page`, `snippet`, or
// `page_image_url` (contract drift). The page must show the passage text, not a blank screen.
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import "../i18n";
import { highlight } from "../knowledge/highlight";
import { withDefaults } from "../knowledge/passage";
import SearchPage from "./SearchPage";

const VERSION = "a1000000-0000-4000-8000-000000000001";

const auth = vi.hoisted(() => ({ knowledge: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../knowledge/useAnswer", () => ({
  useAnswer: () => ({ busy: false, off: true, failed: false, result: null, ask: vi.fn(), clear: vi.fn() }),
}));
vi.mock("../knowledge/PageViewer", () => ({
  default: ({ versionId, page }: { versionId: string; page: number }) => <div data-testid="viewer">{`${versionId}#${page}`}</div>,
}));
vi.mock("../knowledge/useKnowledgeGet", () => ({
  useKnowledgeGet: () => ({ state: "ready", data: { document_title: "TCCC", page_count: 9 }, reload: () => undefined }),
}));

// What the service returned before it filled the contract's three fields.
const drifted = {
  chunk_id: "c1",
  document_id: "d1",
  document_title: "TCCC 1. modulis",
  version_id: VERSION,
  version_number: 1,
  classification: "public",
  page_start: 4,
  page_end: 4,
  heading_path: ["Asiņošana"],
  text: "Žņaugu uzliek virs brūces",
  score: 0.03,
  dense_similarity: null,
  keyword_match: true,
};

afterEach(cleanup);

async function search(result: object) {
  auth.knowledge.mockResolvedValue({ query: "žņaugs", mode: "keyword", results: [result] });
  render(
    <MemoryRouter>
      <SearchPage />
    </MemoryRouter>,
  );
  await userEvent.type(screen.getByLabelText("Ko meklējat?"), "žņaugs");
  await userEvent.click(screen.getByRole("button", { name: "Meklēt" }));
}

describe("search page", () => {
  it("shows the passage text and the first page when the service sends no snippet or page", async () => {
    await search(drifted);
    expect(await screen.findByText("TCCC 1. modulis")).toBeTruthy();
    expect(screen.getByText(/Žņaugu/).tagName).toBe("MARK");
    expect(screen.getByRole("button", { name: /Atvērt 4\. lpp\./ })).toBeTruthy();
  });

  it("opens the page the result names", async () => {
    await search({ ...drifted, page: 4, snippet: "Žņaugu uzliek", page_image_url: `/v1/versions/${VERSION}/pages/4/image` });
    await userEvent.click(await screen.findByRole("button", { name: /Atvērt/ }));
    expect((await screen.findByTestId("viewer")).textContent).toBe(`${VERSION}#4`);
  });
});

describe("a citation's link (AST-07, #220)", () => {
  it("opens the viewer at the version and page the link names", async () => {
    render(
      <MemoryRouter initialEntries={["/assistant"]}>
        <Routes>
          <Route path="/assistant" element={<Link to={`/search?v=${VERSION}&p=4`}>citation</Link>} />
          <Route path="/search" element={<SearchPage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.queryByTestId("viewer")).toBeNull();
    await userEvent.click(screen.getByRole("link", { name: "citation" }));
    expect((await screen.findByTestId("viewer")).textContent).toBe(`${VERSION}#4`);
  });
});

describe("withDefaults", () => {
  it("fills the three fields from what the result does carry", () => {
    const p = withDefaults(drifted as never);
    expect(p.page).toBe(4);
    expect(p.snippet).toBe("Žņaugu uzliek virs brūces");
    expect(p.page_image_url).toBe(`/v1/versions/${VERSION}/pages/4/image`);
  });

  it("keeps the fields the service sent", () => {
    const sent = { ...drifted, page: 2, snippet: "Izvilkums", page_image_url: "/x" };
    const p = withDefaults(sent as never);
    expect([p.page, p.snippet, p.page_image_url]).toEqual([2, "Izvilkums", "/x"]);
  });
});

describe("highlight", () => {
  it("returns nothing, not a crash, for a missing snippet", () => {
    expect(highlight(undefined, "žņaugs")).toEqual([]);
    expect(highlight(null, "žņaugs")).toEqual([]);
  });
});
