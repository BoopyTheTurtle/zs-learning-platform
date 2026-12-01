// Three hints on a practice question (#227, AST-04): a nudge, the slide, the approved explanation.
// The nudge may be AI-written and is then labeled; the third step marks the answer as assisted.
// Core is faked: no network.
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import { ApiError } from "../auth/api";
import type { GradedAnswer, Hint, TestAttempt } from "../moduletest/types";
import PracticePage from "./PracticePage";

const auth = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../knowledge/PageViewer", () => ({
  default: ({ versionId, page }: { versionId: string; page: number }) => <div data-testid="viewer">{`${versionId}:${page}`}</div>,
}));

const COURSE = "c0000000-0000-4000-8000-000000000001";
const MODULE = "a0000000-0000-4000-8000-000000000001";
const ATTEMPT = "b0000000-0000-4000-8000-000000000001";
const HINTS_PATH = `/v1/test-attempts/${ATTEMPT}/questions/q-1/hints?lang=lv`;

const QUESTION = { id: "q-1", version: 1, type: "single" as const, text: "Kam sargs ziņo?", options: [{ id: "a", text: "Dežūrdaļai" }, { id: "b", text: "Nevienam" }], reason: "your_level" as const, level: 1 };

let nudge: Partial<Hint>;
let steps: number[];
let answered: GradedAnswer | null;

function hint(step: number): Hint {
  const base: Hint = { step, origin: "approved_content", topics: [], outcome: null, text: null, source: null, explanation: null, assisted: steps.includes(3) };
  if (step === 1) return { ...base, topics: ["sardze", "ziņošana"], outcome: "Prot nosaukt, kam sargs ziņo.", ...nudge };
  if (step === 2) return { ...base, source: { document_id: "d-1", version_id: "v-1", page: 4 } };
  return { ...base, explanation: "Sargs ziņo dežūrdaļai." };
}

function attempt(): TestAttempt {
  return {
    id: ATTEMPT,
    test_id: null,
    kind: "practice",
    module_id: MODULE,
    course_id: COURSE,
    number: 1,
    state: answered ? "submitted" : "open",
    attempts_left: null,
    questions: [QUESTION],
    practice_answers: answered ? [answered] : [],
  };
}

beforeEach(() => {
  nudge = {};
  steps = [];
  answered = null;
  auth.get.mockImplementation(async (path: string) => {
    if (path.startsWith(`/v1/test-attempts/${ATTEMPT}`)) return attempt();
    throw new ApiError(404, "not found");
  });
  auth.post.mockImplementation(async (path: string, body?: { step?: number; option_ids?: string[] }) => {
    if (path.startsWith(`/v1/modules/${MODULE}/practice-attempts`)) return attempt();
    if (path === HINTS_PATH) {
      steps = [...new Set([...steps, body!.step!])].sort();
      return hint(body!.step!);
    }
    if (path.startsWith(`/v1/test-attempts/${ATTEMPT}/answers`)) {
      answered = {
        answer_id: "ans-1",
        question_id: "q-1",
        type: "single",
        answer: { option_ids: body!.option_ids },
        correct: true,
        correct_option_ids: ["a"],
        explanation: "Sargs ziņo dežūrdaļai.",
        source: { document_id: "d-1", version_id: "v-1", page: 4 },
        grade: { evaluated_by: "rule" },
        review: { state: "none" },
        hints_used: steps,
        assisted: steps.includes(3),
      };
      return { answer: answered, state: "submitted", remaining: 0, level: 1 };
    }
    throw new ApiError(404, "not found");
  });
  window.scrollTo = vi.fn();
});

afterEach(async () => {
  cleanup();
  vi.clearAllMocks();
  await i18n.changeLanguage("lv");
});

async function open() {
  render(
    <MemoryRouter initialEntries={[`/modules/${MODULE}/practice`]}>
      <Routes>
        <Route path="/modules/:moduleId/practice" element={<PracticePage />} />
      </Routes>
    </MemoryRouter>,
  );
  await screen.findByRole("region", { name: "Palīdzība" });
  return userEvent.setup();
}

describe("the three hints of a practice question (AST-04)", () => {
  it("AST-04 the nudge shows the question's topics and the matching learning outcome", async () => {
    const user = await open();
    await user.click(screen.getByRole("button", { name: "1. Mājiens" }));
    expect(auth.post).toHaveBeenCalledWith(HINTS_PATH, { step: 1 });
    expect(await screen.findByText("Tēmas: sardze, ziņošana")).toBeTruthy();
    expect(screen.getByText("Mācību rezultāts: Prot nosaukt, kam sargs ziņo.")).toBeTruthy();
    expect(screen.queryByText("MI rakstīts")).toBeNull();
    expect((screen.getByRole("button", { name: "1. Mājiens" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("AST-04 a model-written nudge is labeled as AI-written", async () => {
    nudge = { origin: "ai", topics: [], outcome: null, text: "Padomā, kurš uzrauga sardzi.", generation: { model: "m", provider: "p", locality: "local" } };
    const user = await open();
    await user.click(screen.getByRole("button", { name: "1. Mājiens" }));
    expect(await screen.findByText("Padomā, kurš uzrauga sardzi.")).toBeTruthy();
    expect(screen.getByText("MI rakstīts")).toBeTruthy();
    expect(screen.queryByText(/Tēmas:/)).toBeNull();
  });

  it("AST-04 the second step opens the source slide", async () => {
    const user = await open();
    await user.click(screen.getByRole("button", { name: "2. Slaids" }));
    expect(auth.post).toHaveBeenCalledWith(HINTS_PATH, { step: 2 });
    expect((await screen.findByTestId("viewer")).textContent).toBe("v-1:4");
    expect(screen.getByText("Atbilde meklējama 4. lapā.")).toBeTruthy();
  });

  it("AST-04 the third step shows the approved explanation and marks the answer assisted", async () => {
    const user = await open();
    expect(screen.getByText(/Pēc skaidrojuma atbilde tiks atzīmēta kā sniegta ar palīdzību/)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "3. Skaidrojums" }));
    expect(await screen.findByText("Sargs ziņo dežūrdaļai.")).toBeTruthy();
    expect(screen.getByText(/Šī atbilde neietekmē jūsu līmeni/)).toBeTruthy();

    await user.click(screen.getByLabelText("Dežūrdaļai"));
    await user.click(screen.getByRole("button", { name: "Pārbaudīt atbildi" }));
    expect(await screen.findByText("Pareizi")).toBeTruthy();
    // The feedback carries the mark; the hints are gone with the question.
    await waitFor(() => expect(screen.queryByRole("region", { name: "Palīdzība" })).toBeNull());
    expect(screen.getByText("Ar palīdzību")).toBeTruthy();
  });

  it("AST-04 an answer given without step three carries no assisted mark", async () => {
    const user = await open();
    await user.click(screen.getByRole("button", { name: "1. Mājiens" }));
    await screen.findByText(/Tēmas:/);
    await user.click(screen.getByLabelText("Dežūrdaļai"));
    await user.click(screen.getByRole("button", { name: "Pārbaudīt atbildi" }));
    expect(await screen.findByText("Pareizi")).toBeTruthy();
    expect(screen.queryByText("Ar palīdzību")).toBeNull();
  });

  it("AST-04 shows the hints in English", async () => {
    await i18n.changeLanguage("en");
    render(
      <MemoryRouter initialEntries={[`/modules/${MODULE}/practice`]}>
        <Routes>
          <Route path="/modules/:moduleId/practice" element={<PracticePage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByRole("button", { name: "1. Hint" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "3. Explanation" })).toBeTruthy();
  });
});
