// The suggestions tab of the question queue (ANA-03, PRN-07) against a stubbed core: no network.
// Core raises the suggestions and writes the audit events; the page must list what it is given,
// ask for the right decision, and change no content itself.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import { ApiError } from "../auth/api";
import type { Suggestion } from "../questionstats/types";
import QuestionQueuePage from "./QuestionQueuePage";

const auth = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn(), del: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));

const COURSE = "c0000000-0000-4000-8000-000000000001";
const MODULE = "a0000000-0000-4000-8000-000000000001";

function suggestion(id: string, over: Partial<Suggestion> = {}): Suggestion {
  return {
    id,
    kind: "high_miss_rate",
    status: "open",
    target: { type: "question", question_id: "q-1", question_version: 1, module_id: MODULE, course_id: COURSE },
    evidence: { answers: 20, misses: 15, miss_rate_percent: 75, threshold_percent: 60, min_answers: 20 },
    raised_at: "2026-12-01T10:00:00Z",
    decided_by: null,
    decided_at: null,
    dismiss_reason: null,
    note: null,
    ...over,
  };
}

let open: Suggestion[];

beforeEach(async () => {
  await i18n.changeLanguage("lv");
  window.history.pushState({}, "", "/questions");
  open = [
    suggestion("s-1"),
    suggestion("s-2", {
      kind: "dead_distractor",
      target: { type: "question", question_id: "q-2", question_version: 3, module_id: MODULE, course_id: COURSE },
      evidence: { option_id: "c", chosen: 0, answers: 50, share_percent: 0, threshold_percent: 2, min_answers: 50 },
    }),
  ];
  auth.get.mockImplementation(async (path: string) => {
    if (path === "/v1/catalog/courses") return [];
    if (path.startsWith("/v1/proposals?")) return [];
    if (path.startsWith("/v1/suggestions")) return open;
    if (path === "/v1/questions/q-1") return { id: "q-1", text: { lv: "Kur liek žņaugu?" } };
    if (path === "/v1/questions/q-2") return { id: "q-2", text: { lv: "Kas jādara vispirms?" } };
    throw new ApiError(404, "not found");
  });
  auth.post.mockImplementation(async (path: string) => {
    const id = path.split("/")[3];
    const found = open.find((s) => s.id === id)!;
    open = open.filter((s) => s.id !== id);
    return { ...found, status: path.endsWith("accept") ? "accepted" : "dismissed" };
  });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

async function openTab() {
  render(<QuestionQueuePage />);
  await userEvent.click(await screen.findByRole("tab", { name: "Ieteikumi" }));
  await screen.findByText("Kur liek žņaugu?");
}

describe("question suggestions", () => {
  it("ANA-03 lists the open suggestions with their numbers", async () => {
    await openTab();
    expect(auth.get).toHaveBeenCalledWith("/v1/suggestions?status=open");
    expect(screen.getByText(/15 no 20 atbildēm nepareizas \(75%\)/)).toBeTruthy();
    expect(await screen.findByText("Kas jādara vispirms?")).toBeTruthy();
    expect(screen.getByText(/Variantu c izvēlējās 0 no 50 atbildēm/)).toBeTruthy();
  });

  it("PRN-07 accepting asks core, offers the editor, and changes no content", async () => {
    await openTab();
    const item = screen.getByText("Kur liek žņaugu?").closest("li")!;
    await userEvent.click(within(item).getByRole("button", { name: "Pieņemt" }));
    await waitFor(() => expect(auth.post).toHaveBeenCalledWith("/v1/suggestions/s-1/accept", {}));
    expect(screen.queryByText("Kur liek žņaugu?", { selector: "p" })).toBeNull();
    const link = await screen.findByRole("link", { name: "Atvērt kursa redaktoru" });
    expect(link.getAttribute("href")).toBe(`/admin/courses/${COURSE}`);
    expect(auth.patch).not.toHaveBeenCalled();
    expect(auth.del).not.toHaveBeenCalled();
  });

  it("PRN-07 dismissing sends the reason and the note, and the suggestion leaves the list", async () => {
    await openTab();
    const item = screen.getByText("Kur liek žņaugu?").closest("li")!;
    await userEvent.click(within(item).getByRole("button", { name: "Noraidīt" }));
    await userEvent.selectOptions(within(item).getByLabelText("Iemesls"), "intended");
    await userEvent.type(within(item).getByLabelText("Piezīme (neobligāta)"), "Grūts ar nolūku");
    await userEvent.click(within(item).getByRole("button", { name: "Noraidīt ieteikumu" }));
    await waitFor(() =>
      expect(auth.post).toHaveBeenCalledWith("/v1/suggestions/s-1/dismiss", { reason: "intended", note: "Grūts ar nolūku" }),
    );
    await waitFor(() => expect(screen.queryByText("Kur liek žņaugu?")).toBeNull());
    expect(screen.getByText("Kas jādara vispirms?")).toBeTruthy();
    expect(auth.patch).not.toHaveBeenCalled();
    expect(auth.del).not.toHaveBeenCalled();
  });

  it("ANA-03 shows an empty tab and a refused decision as such", async () => {
    open = [];
    render(<QuestionQueuePage />);
    await userEvent.click(await screen.findByRole("tab", { name: "Ieteikumi" }));
    expect(await screen.findByText("Nav atvērtu ieteikumu.")).toBeTruthy();
  });

  it("PRN-07 keeps the suggestion when core refuses the decision", async () => {
    auth.post.mockRejectedValue(new ApiError(409, "not open"));
    await openTab();
    const item = screen.getByText("Kur liek žņaugu?").closest("li")!;
    await userEvent.click(within(item).getByRole("button", { name: "Pieņemt" }));
    expect((await within(item).findByRole("alert")).textContent).toContain("neizdevās saglabāt");
    expect(screen.getByText("Kur liek žņaugu?")).toBeTruthy();
  });
});
