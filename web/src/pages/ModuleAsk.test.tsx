// AST-03, AST-05, SEC-03 (#228): on a module's slide the learner asks about that slide. The question
// goes to the answer route scoped to the module's document and the open slide; the answer shows as
// anywhere else, and a new slide clears it. Core and the answer service are faked: no network.
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import ModulePage from "./ModulePage";

const auth = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), knowledge: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../knowledge/PageViewer", () => ({
  default: ({ onPageChange }: { onPageChange: (page: number) => void }) => (
    <button type="button" onClick={() => onPageChange(3)}>
      next slide
    </button>
  ),
}));

const MODULE = "a0000000-0000-4000-8000-000000000001";
const DOCUMENT = "d0000000-0000-4000-8000-000000000001";

const MODULE_JSON = {
  id: MODULE,
  course_id: "c-1",
  position: 1,
  title: { lv: "Sardzes dienests", en: "Guard duty" },
  outcomes: null,
  document_id: DOCUMENT,
  version_id: "v-1",
  page_count: 5,
  test_id: "t-1",
};

const ANSWER = {
  status: "answered",
  mode: "quotes",
  answer: "«Sargs ziņo dežūrdaļai» [1]",
  explanation: [],
  citations: [
    {
      marker: 1,
      quote: "Sargs ziņo dežūrdaļai",
      chunk_id: "c1",
      document_id: DOCUMENT,
      document_title: "Sardzes dienests",
      version_id: "v-1",
      version_number: 1,
      page_start: 2,
      page_end: 2,
      heading_path: [],
    },
  ],
  refusal: null,
  ai: { locality: "local", showcase: false },
};

let aiEnabled: boolean;

beforeEach(async () => {
  aiEnabled = true;
  await i18n.changeLanguage("lv");
  auth.get.mockImplementation(async (path: string) => {
    if (path === `/v1/modules/${MODULE}`) return MODULE_JSON;
    if (path === "/v1/ai/status") return { enabled: aiEnabled };
    throw Object.assign(new Error("not found"), { status: 404 });
  });
  auth.put.mockResolvedValue({});
  auth.knowledge.mockResolvedValue(ANSWER);
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function open(search = "?p=2") {
  render(
    <MemoryRouter initialEntries={[`/modules/${MODULE}${search}`]}>
      <Routes>
        <Route path="/modules/:moduleId" element={<ModulePage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("ask about the slide", () => {
  it("AST-05 sends the module's document and the open slide as the scope", async () => {
    open("?p=2");
    await userEvent.type(await screen.findByLabelText("Jūsu jautājums par 2. slaidu"), "Kam sargs ziņo?");
    await userEvent.click(screen.getByRole("button", { name: "Jautāt" }));
    expect(auth.knowledge).toHaveBeenCalledTimes(1);
    const [path, init] = auth.knowledge.mock.calls[0];
    expect(path).toBe("/v1/answer");
    expect(JSON.parse(init.body)).toEqual({
      question: "Kam sargs ziņo?",
      language: "lv",
      scope: { document_id: DOCUMENT, page: 2 },
    });
    expect(await screen.findByText(/Sargs ziņo dežūrdaļai/)).toBeTruthy();
  });

  it("AST-05 a new slide clears the answer and scopes the next question to it", async () => {
    open("?p=2");
    await userEvent.type(await screen.findByLabelText("Jūsu jautājums par 2. slaidu"), "Kam sargs ziņo?");
    await userEvent.click(screen.getByRole("button", { name: "Jautāt" }));
    await screen.findByText(/Sargs ziņo dežūrdaļai/);
    await userEvent.click(screen.getByRole("button", { name: "next slide" }));
    expect(screen.queryByText(/Sargs ziņo dežūrdaļai/)).toBeNull();
    await userEvent.type(await screen.findByLabelText("Jūsu jautājums par 3. slaidu"), "Un tad?");
    await userEvent.click(screen.getByRole("button", { name: "Jautāt" }));
    expect(JSON.parse(auth.knowledge.mock.calls[1][1].body).scope).toEqual({ document_id: DOCUMENT, page: 3 });
  });

  it("SEC-03 a refusal shows as the service words it, with no hint that a document exists", async () => {
    auth.knowledge.mockResolvedValue({
      status: "refused",
      mode: "quotes",
      answer: null,
      explanation: [],
      citations: [],
      refusal: { reason: "off_topic", message: "Nav avota, kas atbalsta atbildi.", pointer: null },
      ai: { locality: "local", showcase: false },
    });
    open("?p=2");
    await userEvent.type(await screen.findByLabelText("Jūsu jautājums par 2. slaidu"), "Kas?");
    await userEvent.click(screen.getByRole("button", { name: "Jautāt" }));
    expect(await screen.findByText(/Nav avota, kas atbalsta atbildi/)).toBeTruthy();
  });

  it("the form is replaced by a note while the AI is switched off", async () => {
    aiEnabled = false;
    open("?p=2");
    expect(await screen.findByText(/Administrators ir izslēdzis AI funkcijas/)).toBeTruthy();
    expect(screen.queryByLabelText("Jūsu jautājums par 2. slaidu")).toBeNull();
  });
});
