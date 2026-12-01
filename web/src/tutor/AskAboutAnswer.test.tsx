// AST-03, SEC-19, PRN-07, SCN-06 (#229): after a submitted test the learner asks about an answer,
// and a follow-up continues the same conversation. Core is faked: no network.
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../auth/api";
import i18n from "../i18n";
import Feedback from "../moduletest/Feedback";
import type { GradedAnswer, TestQuestion, TestResult } from "../moduletest/types";

const VERSION = "a1000000-0000-4000-8000-000000000001";
const auth = vi.hoisted(() => ({ post: vi.fn(), get: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../knowledge/PageViewer", () => ({ default: () => <div data-testid="viewer" /> }));

const QUESTION = { id: "q-1", type: "single", text: "Kas jādara vispirms?", options: [] } as unknown as TestQuestion;
const ANSWER = {
  answer_id: "ans-1",
  question_id: "q-1",
  type: "single",
  answer: { option_ids: ["b"] },
  correct: false,
  explanation: "Vispirms drošība.",
  source: { document_id: "d-1", version_id: VERSION, page: 2 },
  review: { state: "none" },
} as unknown as GradedAnswer;
const RESULT = {
  attempt_id: "att-1",
  number: 1,
  status: "final",
  total: 1,
  correct: 0,
  score_percent: 0,
  pass_mark_percent: 80,
  passed: false,
  pending_answers: 0,
  answers: [ANSWER],
} as unknown as TestResult;

function turn(id: string, question: string, text: string) {
  return {
    id,
    conversation_id: "conv-1",
    created_at: "2026-12-02T10:00:00Z",
    question,
    context: { answer_id: "ans-1" },
    module_id: "m-1",
    answer: {
      status: "answered",
      mode: "quotes",
      answer: `«${text}» [1]`,
      explanation: [],
      citations: [],
      refusal: null,
      ai: { locality: "local", showcase: false },
    },
  };
}

HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
  this.setAttribute("open", "");
};

beforeEach(async () => {
  await i18n.changeLanguage("en");
  auth.get.mockResolvedValue({ enabled: true });
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

async function openPanel(kind: "module" | "practice" = "module") {
  render(<Feedback result={RESULT} questions={[QUESTION]} versionId={VERSION} kind={kind} />);
  await userEvent.click(screen.getByRole("button", { name: "Ask about this answer" }));
}

describe("ask about an answer", () => {
  it("AST-03 opens a conversation about the answer, then a follow-up continues it", async () => {
    auth.post.mockResolvedValueOnce({ id: "conv-1", turns: [turn("t-1", "Kāpēc tā?", "Vispirms drošība.")] });
    auth.post.mockResolvedValueOnce(turn("t-2", "Un tālāk?", "Tad palīdzība."));
    await openPanel();
    await userEvent.type(screen.getByLabelText("Your question about this answer"), "Kāpēc tā?");
    await userEvent.click(screen.getByRole("button", { name: /^Ask$/ }));
    expect(auth.post).toHaveBeenNthCalledWith(1, "/v1/tutor/conversations?lang=en", {
      question: "Kāpēc tā?",
      context: { answer_id: "ans-1" },
    });
    await screen.findByText("Kāpēc tā?");
    await userEvent.type(screen.getByLabelText("Your follow-up question"), "Un tālāk?");
    await userEvent.click(screen.getByRole("button", { name: /^Ask$/ }));
    expect(auth.post).toHaveBeenNthCalledWith(2, "/v1/tutor/conversations/conv-1/turns?lang=en", {
      question: "Un tālāk?",
    });
    await screen.findByText("Un tālāk?");
    expect(screen.getByText("Kāpēc tā?")).toBeTruthy(); // the earlier turn stays
  });

  it("PRN-07 says so when core keeps the tutor silent during a graded test", async () => {
    auth.post.mockRejectedValue(new ApiError(409, "conflict", { code: "graded_attempt_open" }));
    await openPanel();
    await userEvent.type(screen.getByLabelText("Your question about this answer"), "Kāpēc?");
    await userEvent.click(screen.getByRole("button", { name: /^Ask$/ }));
    expect((await screen.findByRole("alert")).textContent).toContain("silent while a graded test is open");
  });

  it("SCN-06 shows no form while the AI is off, and the answers stay open", async () => {
    auth.get.mockResolvedValue({ enabled: false });
    await openPanel();
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("switched the AI features off"));
    expect(screen.queryByLabelText("Your question about this answer")).toBeNull();
    expect(screen.getByText("Vispirms drošība.")).toBeTruthy();
  });

  it("AST-03 offers the action on a submitted test, not in practice", () => {
    render(<Feedback result={RESULT} questions={[QUESTION]} versionId={VERSION} kind="practice" />);
    expect(screen.queryByRole("button", { name: "Ask about this answer" })).toBeNull();
  });
});
