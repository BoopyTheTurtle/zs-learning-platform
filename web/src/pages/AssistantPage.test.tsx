// AST-03, ADR-0011 (#222): an explanation shows above its sources with a visible AI-written label,
// each sentence linking to its quotes; a quotes answer renders as before. The answer service is faked.
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import AssistantPage from "./AssistantPage";

const auth = vi.hoisted(() => ({ knowledge: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../auth/useCoreGet", () => ({ useCoreGet: () => ({ state: "ready", data: { enabled: true } }) }));

const VERSION = "a1000000-0000-4000-8000-000000000001";

function citation(marker: number, quote: string) {
  return {
    marker,
    quote,
    chunk_id: `c${marker}`,
    document_id: "d1",
    document_title: "Dienesta gaita",
    version_id: VERSION,
    version_number: 2,
    page_start: 3,
    page_end: 3,
    heading_path: ["Mācību operācija"],
  };
}

const quotes = {
  status: "answered",
  mode: "quotes",
  answer: "«Mācību operācija ilgst 3 dienas» [1]",
  explanation: [],
  citations: [citation(1, "Mācību operācija ilgst 3 dienas"), citation(2, "Plānu apstiprina komandieris")],
  refusal: null,
  ai: { locality: "local", showcase: false },
};

const explained = {
  ...quotes,
  mode: "explanation",
  explanation: [
    { text: "Mācību operācija ilgst trīs dienas.", markers: [1] },
    { text: "Tās plānu apstiprina komandieris.", markers: [2, 1] },
  ],
};

afterEach(async () => {
  cleanup();
  vi.clearAllMocks();
  await i18n.changeLanguage("lv");
});

async function ask(result: object) {
  auth.knowledge.mockResolvedValue(result);
  render(
    <MemoryRouter>
      <AssistantPage />
    </MemoryRouter>,
  );
  const lv = i18n.language === "lv";
  await userEvent.type(screen.getByLabelText(lv ? "Jūsu jautājums" : "Your question"), "Cik ilgi ilgst operācija?");
  await userEvent.click(screen.getByRole("button", { name: lv ? "Jautāt" : "Ask" }));
}

describe("the answer view", () => {
  it("AST-03 shows the explanation above its sources with the AI-written label", async () => {
    await ask(explained);
    const explanation = await screen.findByRole("group", { name: "Skaidrojums" });
    expect(within(explanation).getByRole("note").textContent).toBe("MI rakstīts");
    const sentences = within(explanation).getAllByRole("listitem");
    expect(sentences.map((s) => s.textContent)).toEqual(["Mācību operācija ilgst trīs dienas. [1]", "Tās plānu apstiprina komandieris. [2][1]"]);
    // The explanation comes first in the document; the quotes follow under their own heading.
    const sources = screen.getByRole("heading", { name: /Avoti/ });
    expect(explanation.compareDocumentPosition(sources) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByText("Mācību operācija ilgst 3 dienas").tagName).toBe("BLOCKQUOTE");
  });

  it("AST-03 links each sentence to the quotes it rests on", async () => {
    await ask(explained);
    const explanation = await screen.findByRole("group", { name: "Skaidrojums" });
    const second = within(explanation).getAllByRole("listitem")[1];
    const links = within(second).getAllByRole("link");
    expect(links.map((a) => a.getAttribute("href"))).toEqual(["#answer-source-2", "#answer-source-1"]);
    expect(links[0].getAttribute("aria-label")).toBe("2. avots");
    for (const link of links) {
      const target = document.getElementById(link.getAttribute("href")!.slice(1))!;
      expect(target.querySelector("blockquote")).toBeTruthy();
    }
    expect(document.getElementById("answer-source-2")!.textContent).toContain("Plānu apstiprina komandieris");
  });

  it("AST-03 labels the explanation in English too", async () => {
    await i18n.changeLanguage("en");
    await ask(explained);
    const explanation = await screen.findByRole("group", { name: "Explanation" });
    expect(within(explanation).getByRole("note").textContent).toBe("AI-written");
    expect(within(explanation).getAllByRole("link")[0].getAttribute("aria-label")).toBe("Source 1");
  });

  it("ADR-0011 renders a quotes answer as before, with no AI-written label", async () => {
    await ask(quotes);
    expect(await screen.findByRole("heading", { name: "Atbilde no apstiprinātiem avotiem" })).toBeTruthy();
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.queryByText("MI rakstīts")).toBeNull();
    expect(screen.queryByRole("group", { name: "Skaidrojums" })).toBeNull();
  });

  it("ADR-0011 treats an answer without a mode as quotes, and shows no sentences without the mode", async () => {
    // A service from before #222 sends neither field; a stray `explanation` without the mode is not shown.
    const older: Record<string, unknown> = { ...quotes, explanation: explained.explanation };
    delete older.mode;
    await ask(older);
    expect(await screen.findByRole("heading", { name: "Atbilde no apstiprinātiem avotiem" })).toBeTruthy();
    expect(screen.queryByText("MI rakstīts")).toBeNull();
    expect(screen.queryByText(/trīs dienas/)).toBeNull();
  });

  it("AST-07 links each citation to the page viewer, at the page the quote starts on", async () => {
    const paged = quotes.citations.map((c, i) => ({ ...c, page_start: 3, page_end: 5, page: 3 + i, page_image_url: `/v1/versions/${VERSION}/pages/${3 + i}/image` }));
    await ask({ ...quotes, citations: paged });
    const first = await screen.findByRole("link", { name: "Atvērt 3. lpp." });
    // The same address a search result opens: the search page reads ?v and ?p and shows the viewer.
    expect(first.getAttribute("href")).toBe(`/search?v=${VERSION}&p=3`);
    expect(screen.getByRole("link", { name: "Atvērt 4. lpp." }).getAttribute("href")).toBe(`/search?v=${VERSION}&p=4`);
    expect(document.getElementById("answer-source-2")!.contains(screen.getByRole("link", { name: "Atvērt 4. lpp." }))).toBe(true);
  });

  it("AST-07 links the citations of an explanation too", async () => {
    const paged = explained.citations.map((c) => ({ ...c, page: 3, page_image_url: `/v1/versions/${VERSION}/pages/3/image` }));
    await ask({ ...explained, citations: paged });
    expect((await screen.findAllByRole("link", { name: "Atvērt 3. lpp." })).length).toBe(2);
  });

  it("AST-07 shows a citation without a page link when the service names no page", async () => {
    await ask(quotes);
    await screen.findByText("Mācību operācija ilgst 3 dienas");
    expect(screen.queryByRole("link", { name: /Atvērt/ })).toBeNull();
  });

  it("AST-06 shows a refusal with no explanation", async () => {
    await ask({ ...quotes, status: "refused", answer: null, citations: [], refusal: { reason: "medic_level", message: "Jautājiet instruktoram.", pointer: null } });
    expect((await screen.findByRole("status")).textContent).toContain("Jautājiet instruktoram.");
    expect(screen.queryByText("MI rakstīts")).toBeNull();
  });
});
