// The learner's request for a human review under an AI-evaluated grade (LRN-14, PRN-08), against a
// stubbed core. The AI grade stays until an instructor decides; the button shows once per grade.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import { ApiError } from "../auth/api";
import Feedback from "./Feedback";
import type { GradedAnswer, TestQuestion, TestResult } from "./types";

const VERSION = "a1000000-0000-4000-8000-000000000001";

const auth = vi.hoisted(() => ({ post: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../knowledge/PageViewer", () => ({ default: () => <div data-testid="viewer" /> }));

const QUESTION = { id: "q-1", type: "free_text", text: "Ko darīt ar ugunskuru?", options: [] } as unknown as TestQuestion;

function answer(over: Partial<GradedAnswer> = {}): GradedAnswer {
  return {
    answer_id: "ans-1",
    question_id: "q-1",
    type: "free_text",
    answer: { text: "Atstāt." },
    correct: false,
    explanation: "Ugunskurs jānodzēš.",
    source: { document_id: "d-1", version_id: VERSION, page: 2 },
    grade: { evaluated_by: "ai", reason: "Atbilde neminēja uguni." },
    review: { state: "none" },
    ...over,
  };
}

function result(a: GradedAnswer): TestResult {
  return {
    attempt_id: "att-1",
    number: 1,
    status: "final",
    total: 1,
    correct: 0,
    score_percent: 0,
    pass_mark_percent: 80,
    passed: false,
    pending_answers: 0,
    answers: [a],
  };
}

function show(a: GradedAnswer) {
  render(<Feedback result={result(a)} questions={[QUESTION]} versionId={VERSION} />);
}

beforeEach(() => {
  auth.post.mockReset();
  auth.post.mockResolvedValue({});
});
afterEach(cleanup);

describe("Feedback: asking for a human review", () => {
  it("offers the request under an AI-evaluated grade and posts it once", async () => {
    const user = userEvent.setup();
    show(answer());
    await user.click(screen.getByRole("button", { name: /Lūgt instruktoram pārskatīt/ }));
    await waitFor(() => expect(auth.post).toHaveBeenCalledWith("/v1/answers/ans-1/review-requests", {}));
    expect(await screen.findByText(/Pārskatīšana pieprasīta/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Lūgt instruktoram pārskatīt/ })).toBeNull();
  });

  it("shows the request as made when core already has one", () => {
    show(answer({ review: { state: "requested", reason: "learner_request" } }));
    expect(screen.getByText(/Pārskatīšana pieprasīta/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Lūgt instruktoram pārskatīt/ })).toBeNull();
  });

  it("treats a second request (409) as already made", async () => {
    const user = userEvent.setup();
    auth.post.mockRejectedValue(new ApiError(409, "already_requested"));
    show(answer());
    await user.click(screen.getByRole("button", { name: /Lūgt instruktoram pārskatīt/ }));
    expect(await screen.findByText(/Pārskatīšana pieprasīta/)).toBeTruthy();
  });

  it("says so, and keeps the button, when the request fails", async () => {
    const user = userEvent.setup();
    auth.post.mockRejectedValue(new ApiError(500, "boom"));
    show(answer());
    await user.click(screen.getByRole("button", { name: /Lūgt instruktoram pārskatīt/ }));
    expect((await screen.findByRole("alert")).textContent).toContain("Pieprasījumu neizdevās nosūtīt");
    expect((screen.getByRole("button", { name: /Lūgt instruktoram pārskatīt/ }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("LRN-14 lists each expected point as covered or missing, and shows the slide quote", () => {
    show(
      answer({
        grade: {
          evaluated_by: "ai",
          reason: "Trūkst pārbaudes.",
          quote: "Pirms aiziešanas ugunskuru aplej ar ūdeni.",
          source_page: 2,
          points: [
            { text: "Aplej ar ūdeni", covered: true, weight: 1 },
            { text: "Pārbauda, vai pelni ir auksti", covered: false, weight: 1 },
          ],
        },
      }),
    );
    const points = within(screen.getByText("Sagaidāmie punkti").parentElement as HTMLElement).getAllByRole("listitem");
    expect(points.map((p) => p.textContent)).toEqual(["Minēts: Aplej ar ūdeni", "Trūkst: Pārbauda, vai pelni ir auksti"]);
    expect(screen.getByText("Pirms aiziešanas ugunskuru aplej ar ūdeni.").tagName).toBe("BLOCKQUOTE");
    expect(screen.getByText(/Citāts no avota lapas \(2\. lpp\.\)/)).toBeTruthy();
  });

  it("LRN-14 shows the points and the quote in English too", async () => {
    await i18n.changeLanguage("en");
    show(
      answer({
        grade: {
          evaluated_by: "ai",
          reason: "The check is missing.",
          quote: "Pirms aiziešanas ugunskuru aplej ar ūdeni.",
          source_page: 2,
          points: [
            { text: "Douse with water", covered: true, weight: 1 },
            { text: "Check the ashes are cold", covered: false, weight: 1 },
          ],
        },
      }),
    );
    expect(screen.getByText("Expected points")).toBeTruthy();
    expect(screen.getByText("Covered:")).toBeTruthy();
    expect(screen.getByText("Missing:")).toBeTruthy();
    expect(screen.getByText(/The passage of the source page \(page 2\)/)).toBeTruthy();
    await i18n.changeLanguage("lv");
  });

  it("LRN-14 names a partly right answer as such, with its share", () => {
    show(
      answer({
        score: 0.6667,
        grade: {
          evaluated_by: "ai",
          reason: "Trūkst pārbaudes.",
          points: [
            { text: "Aplej ar ūdeni", covered: true, weight: 2 },
            { text: "Pārbauda pelnus", covered: false, weight: 1 },
          ],
        },
      }),
    );
    expect(screen.getByText("Daļēji pareizi (67%)")).toBeTruthy();
    expect(screen.queryByText("Nepareizi")).toBeNull();
  });

  it("keeps the plain verdict for an answer that scores nothing or everything", () => {
    show(answer({ score: 0 }));
    expect(screen.queryByText(/Daļēji pareizi/)).toBeNull();
    cleanup();
    show(answer({ score: 1, correct: true }));
    expect(screen.queryByText(/Daļēji pareizi/)).toBeNull();
  });

  it("LRN-13 lists the points an instructor judged, under the instructor's grade", () => {
    show(
      answer({
        score: 0.5,
        grade: {
          evaluated_by: "human",
          comment: "Viens punkts ir.",
          graded_by: "zs-instructor1",
          points: [
            { text: "Aplej ar ūdeni", covered: true, weight: 1 },
            { text: "Pārbauda pelnus", covered: false, weight: 1 },
          ],
        },
        review: { state: "resolved", reason: "learner_request" },
      }),
    );
    const points = within(screen.getByText("Sagaidāmie punkti").parentElement as HTMLElement).getAllByRole("listitem");
    expect(points.map((p) => p.textContent)).toEqual(["Minēts: Aplej ar ūdeni", "Trūkst: Pārbauda pelnus"]);
    expect(screen.getByText("Daļēji pareizi (50%)")).toBeTruthy();
  });

  it("shows no point list under a grade that carries none", () => {
    show(answer());
    expect(screen.queryByText("Sagaidāmie punkti")).toBeNull();
    expect(document.querySelector("blockquote")).toBeNull();
  });

  it("offers nothing under a grade made by rule", () => {
    show(answer({ type: "single", grade: { evaluated_by: "rule" } }));
    expect(screen.queryByRole("button", { name: /Lūgt instruktoram pārskatīt/ })).toBeNull();
  });

  it("labels a grade an instructor made, with the comment, and offers no request", () => {
    show(
      answer({
        correct: true,
        grade: { evaluated_by: "human", comment: "Atbilde aptver visu.", graded_by: "zs-instructor1" },
        review: { state: "resolved", reason: "learner_request" },
      }),
    );
    expect(screen.getByText("Novērtēja instruktors")).toBeTruthy();
    expect(screen.getByText(/Atbilde aptver visu\./)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Lūgt instruktoram pārskatīt/ })).toBeNull();
    expect(screen.queryByText("MI izvērtēts")).toBeNull();
  });
});
