// The instructor's review queue (LRN-14, PRN-08, SEC-19) against a stubbed core: no network, and the
// page viewer stubbed. What core does with a grade (the history, the score, the audit event) belongs
// to core's tests; here the page must ask for the right operations and show what it was given.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "../i18n";
import { ApiError } from "../auth/api";
import type { QueueGrade, ReviewItem } from "../reviews/types";
import { routes, visibleTo } from "../routes";
import ReviewQueuePage from "./ReviewQueuePage";

const VERSION = "a1000000-0000-4000-8000-000000000001";

function grade(over: Partial<QueueGrade> = {}): QueueGrade {
  return {
    id: "g-1",
    evaluated_by: "ai",
    verdict: "incorrect",
    graded_at: "2026-10-31T09:00:00Z",
    current: true,
    reason: "Atbilde neminēja uguni.",
    quote: "Ugunskuru nodzēš ar ūdeni.",
    source_page: 2,
    ...over,
  };
}

function item(n: number, over: Partial<ReviewItem> = {}): ReviewItem {
  return {
    answer_id: `ans-${n}`,
    review: { state: "requested", reason: "learner_request" },
    learner_id: `zs-learner${n}`,
    group_id: "alpha",
    course: { id: "c-1", title: { lv: "TCCC kurss", en: "TCCC course" } },
    module: { id: "m-1", title: { lv: "1. modulis", en: "Module 1" } },
    question: {
      id: `q-${n}`,
      type: "free_text",
      text: { lv: `Ko darīt ar ugunskuru ${n}?`, en: `What to do with the fire ${n}?` },
      explanation: { lv: "Nodzēst.", en: "Put it out." },
      expected_points: [{ lv: "Nodzēst ugunskuru", en: "Put the fire out" }],
      grader: "ai",
      source: { document_id: "d-1", version_id: VERSION, page: 2 },
    },
    answer: { text: `Mana atbilde ${n}` },
    grade: grade(),
    grade_history: [grade()],
    requested_at: `2026-10-31T09:0${n}:00Z`,
    resolved_at: null,
    ...over,
  };
}

const auth = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../knowledge/PageViewer", () => ({
  default: ({ versionId, page }: { versionId: string; page: number }) => (
    <div data-testid="viewer">{`${versionId}#${page}`}</div>
  ),
}));

let queue: ReviewItem[];

beforeEach(() => {
  queue = [item(1), item(2, { review: { state: "awaiting_human", reason: "ai_off" }, grade: null, grade_history: [] })];
  auth.get.mockReset();
  auth.post.mockReset();
  auth.get.mockImplementation(async (path: string) => {
    if (path.startsWith("/v1/review-queue")) return queue;
    throw new Error(`unexpected GET ${path}`);
  });
  auth.post.mockImplementation(async () => ({}));
});
afterEach(cleanup);

describe("ReviewQueuePage", () => {
  it("is for instructors only", () => {
    const route = routes.find((r) => r.path === "/reviews")!;
    expect(route).toBeTruthy();
    expect(visibleTo(route, ["instructor"])).toBe(true);
    for (const role of ["learner", "content_owner", "admin"] as const) {
      expect(visibleTo(route, [role])).toBe(false);
    }
  });

  it("asks for the open queue and lists each answer with the learner's pseudonymous ID", async () => {
    render(<ReviewQueuePage />);
    expect(await screen.findByText("Mana atbilde 1")).toBeTruthy();
    expect(auth.get).toHaveBeenCalledWith("/v1/review-queue?state=open");
    expect(screen.getByText(/zs-learner1/)).toBeTruthy();
    expect(screen.getByText("Mana atbilde 2")).toBeTruthy();
  });

  it("shows the AI's reason and quote, labeled, and the reason the answer is in the queue", async () => {
    render(<ReviewQueuePage />);
    const first = (await screen.findByText("Mana atbilde 1")).closest("li")!;
    expect(within(first).getByText("MI izvērtēts")).toBeTruthy();
    expect(within(first).getByText("Atbilde neminēja uguni.")).toBeTruthy();
    expect(within(first).getByText("Ugunskuru nodzēš ar ūdeni.")).toBeTruthy();
    expect(within(first).getByText("Izglītojamais lūdza pārskatīt")).toBeTruthy();
    const second = screen.getByText("Mana atbilde 2").closest("li")!;
    expect(within(second).getByText("MI izslēgts vai nav pieejams")).toBeTruthy();
    expect(within(second).getByText(/Vērtējuma vēl nav/)).toBeTruthy();
  });

  it("LRN-14 shows the learner's note beside the answer", async () => {
    queue = [item(1, { review: { state: "requested", reason: "learner_request", note: "Es rakstīju par ūdeni." } }), queue[1]];
    render(<ReviewQueuePage />);
    const first = (await screen.findByText("Mana atbilde 1")).closest("li")!;
    expect(within(first).getByText("Izglītojamā piezīme")).toBeTruthy();
    expect(within(first).getByText("Es rakstīju par ūdeni.")).toBeTruthy();
    const second = screen.getByText("Mana atbilde 2").closest("li")!;
    expect(within(second).queryByText("Izglītojamā piezīme")).toBeNull();
  });

  it("opens the source page of the question in the page viewer", async () => {
    const user = userEvent.setup();
    render(<ReviewQueuePage />);
    const first = (await screen.findByText("Mana atbilde 1")).closest("li")!;
    await user.click(within(first).getByRole("button", { name: /Atvērt avota lapu/ }));
    expect((within(first).getByTestId("viewer")).textContent).toContain(`${VERSION}#2`);
  });

  it("grades as a human with the verdict and the optional comment, then reloads the queue", async () => {
    const user = userEvent.setup();
    render(<ReviewQueuePage />);
    const first = (await screen.findByText("Mana atbilde 1")).closest("li")!;
    await user.type(within(first).getByRole("textbox"), "  Atbilde aptver visu.  ");
    queue = [queue[1]];
    await user.click(within(first).getByRole("button", { name: "Atzīmēt kā pareizu" }));
    await waitFor(() =>
      expect(auth.post).toHaveBeenCalledWith("/v1/answers/ans-1/grades", {
        verdict: "correct",
        comment: "Atbilde aptver visu.",
      }),
    );
    await waitFor(() => expect(screen.queryByText("Mana atbilde 1")).toBeNull());
    expect(screen.getByText("Mana atbilde 2")).toBeTruthy();
  });

  it("sends no comment key when the field is empty, and can mark an answer incorrect", async () => {
    const user = userEvent.setup();
    render(<ReviewQueuePage />);
    const first = (await screen.findByText("Mana atbilde 1")).closest("li")!;
    await user.click(within(first).getByRole("button", { name: "Atzīmēt kā nepareizu" }));
    await waitFor(() =>
      expect(auth.post).toHaveBeenCalledWith("/v1/answers/ans-1/grades", { verdict: "incorrect" }),
    );
  });

  it("LRN-13 grades per expected point, starting from what the AI judged", async () => {
    const user = userEvent.setup();
    const judged = grade({
      points: [
        { text: "Aplej ar ūdeni", covered: true, weight: 1 },
        { text: "Pārbauda pelnus", covered: false, weight: 1 },
        { text: "Neatstāj bez uzraudzības", covered: false, weight: 1 },
      ],
    });
    queue = [
      item(1, {
        question: {
          ...item(1).question,
          expected_points: [
            { lv: "Aplej ar ūdeni", en: "" },
            { lv: "Pārbauda pelnus", en: "" },
            { lv: "Neatstāj bez uzraudzības", en: "" },
          ],
        },
        grade: judged,
        grade_history: [judged],
      }),
    ];
    render(<ReviewQueuePage />);
    const first = (await screen.findByText("Mana atbilde 1")).closest("li")!;
    // The AI's judgement per point shows in the grade.
    expect(within(first).getByText("Minēts:")).toBeTruthy();
    expect(within(first).getAllByText("Trūkst:")).toHaveLength(2);
    const boxes = within(within(first).getByRole("group", { name: /Vērtēt pa punktiem/ })).getAllByRole(
      "checkbox",
    ) as HTMLInputElement[];
    expect(boxes.map((b) => b.checked)).toEqual([true, false, false]);
    await user.click(within(first).getByRole("checkbox", { name: "Pārbauda pelnus" }));
    await user.click(within(first).getByRole("button", { name: "Saglabāt vērtējumu pa punktiem" }));
    await waitFor(() =>
      expect(auth.post).toHaveBeenCalledWith("/v1/answers/ans-1/grades", { points: [true, true, false] }),
    );
  });

  it("offers no per-point grade for a question with one expected point", async () => {
    render(<ReviewQueuePage />);
    const first = (await screen.findByText("Mana atbilde 1")).closest("li")!;
    expect(within(first).queryByRole("group", { name: /Vērtēt pa punktiem/ })).toBeNull();
    expect(within(first).queryByRole("button", { name: "Saglabāt vērtējumu pa punktiem" })).toBeNull();
  });

  it("PRN-08 remembers the decision by default and sends no reuse key", async () => {
    const user = userEvent.setup();
    render(<ReviewQueuePage />);
    const first = (await screen.findByText("Mana atbilde 1")).closest("li")!;
    const reuse = within(first).getByRole("checkbox", { name: /Atcerēties šo lēmumu/ }) as HTMLInputElement;
    expect(reuse.checked).toBe(true);
    await user.click(within(first).getByRole("button", { name: "Atzīmēt kā pareizu" }));
    await waitFor(() => expect(auth.post).toHaveBeenCalledWith("/v1/answers/ans-1/grades", { verdict: "correct" }));
  });

  it("PRN-08 sends reuse false when the instructor marks the decision as a one-off", async () => {
    const user = userEvent.setup();
    render(<ReviewQueuePage />);
    const first = (await screen.findByText("Mana atbilde 1")).closest("li")!;
    await user.click(within(first).getByRole("checkbox", { name: /Atcerēties šo lēmumu/ }));
    await user.click(within(first).getByRole("button", { name: "Atzīmēt kā pareizu" }));
    await waitFor(() =>
      expect(auth.post).toHaveBeenCalledWith("/v1/answers/ans-1/grades", { verdict: "correct", reuse: false }),
    );
  });

  it("PRN-08 offers the choice for an answer the AI left pending, and not for one a human grades", async () => {
    queue = [
      queue[1],
      item(3, {
        review: { state: "awaiting_human", reason: "grader_human" },
        question: { ...item(3).question, grader: "human" },
        grade: null,
        grade_history: [],
      }),
    ];
    render(<ReviewQueuePage />);
    const left = (await screen.findByText("Mana atbilde 2")).closest("li")!;
    expect(within(left).getByRole("checkbox", { name: /Atcerēties šo lēmumu/ })).toBeTruthy();
    const human = screen.getByText("Mana atbilde 3").closest("li")!;
    expect(within(human).queryByRole("checkbox", { name: /Atcerēties šo lēmumu/ })).toBeNull();
  });

  it("keeps the item and says so when the grade does not save", async () => {
    const user = userEvent.setup();
    auth.post.mockRejectedValue(new ApiError(500, "boom"));
    render(<ReviewQueuePage />);
    const first = (await screen.findByText("Mana atbilde 1")).closest("li")!;
    await user.click(within(first).getByRole("button", { name: "Atzīmēt kā pareizu" }));
    expect((await within(first).findByRole("alert")).textContent).toContain("Vērtējumu neizdevās saglabāt");
    expect(screen.getByText("Mana atbilde 1")).toBeTruthy();
  });

  it("switches to resolved items", async () => {
    const user = userEvent.setup();
    render(<ReviewQueuePage />);
    await screen.findByText("Mana atbilde 1");
    queue = [
      item(3, {
        review: { state: "resolved", reason: "learner_request" },
        grade: grade({ evaluated_by: "human", verdict: "correct", reason: undefined, quote: undefined, comment: "Labi." }),
        grade_history: [grade({ current: false }), grade({ id: "g-2", evaluated_by: "human", verdict: "correct" })],
        resolved_at: "2026-10-31T10:00:00Z",
      }),
    ];
    await user.click(screen.getByRole("button", { name: "Izskatītās" }));
    expect(await screen.findByText("Mana atbilde 3")).toBeTruthy();
    expect(auth.get).toHaveBeenLastCalledWith("/v1/review-queue?state=resolved");
    const resolved = screen.getByText("Mana atbilde 3").closest("li")!;
    expect(within(resolved).getByText("Instruktors")).toBeTruthy();
    expect(within(resolved).getByText(/Saglabāti iepriekšējie vērtējumi: 1/)).toBeTruthy();
    expect(within(resolved).queryByRole("button", { name: "Atzīmēt kā pareizu" })).toBeNull();
  });

  it("says plainly when nothing waits", async () => {
    queue = [];
    render(<ReviewQueuePage />);
    expect(await screen.findByText("Neviena atbilde negaida pārskatīšanu.")).toBeTruthy();
  });

  it("shows an error when the queue does not load", async () => {
    auth.get.mockRejectedValue(new Error("down"));
    render(<ReviewQueuePage />);
    expect(await screen.findByRole("alert")).toBeTruthy();
  });
});
