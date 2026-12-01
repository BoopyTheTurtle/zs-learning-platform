// The medical reviewer's queue (ADR-0011, CNT-03, PRN-07, #244) against a stubbed core. Core decides
// who may approve and when a question is published; here the page must ask for the right list and
// call the medical approval, never the content owner's.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "../i18n";
import { ApiError } from "../auth/api";
import type { MedicalReview, Proposal, Question } from "../questions/types";
import { routes, visibleTo } from "../routes";
import MedicalReviewPage from "./MedicalReviewPage";

const COURSE = "c0000000-0000-4000-8000-000000000001";
const MODULE = "a0000000-0000-4000-8000-000000000001";
const VERSION = "a1000000-0000-4000-8000-000000000001";
const PENDING: MedicalReview = { required: true, state: "pending", approved_by: null, approved_at: null, question_version: null };

function question(n: number): Question {
  return {
    id: `q-${n}`,
    module_id: MODULE,
    version: 1,
    status: "draft",
    origin: "ai",
    proposal_id: `p-${n}`,
    type: "single",
    critical: false,
    tier: "CLS",
    text: { lv: `Jautājums ${n}` },
    explanation: { lv: `Paskaidrojums ${n}` },
    options: [
      { id: "a", text: { lv: "Pareizā atbilde" }, correct: true },
      { id: "b", text: { lv: "Nepareizā atbilde" }, correct: false },
    ],
    source: { document_id: "d-1", version_id: VERSION, page: n + 1 },
    topics: [],
    generation: { model: "sample-model", provider: "sample", locality: "local" },
    created_by: "service:drafter",
    created_at: `2026-12-01T10:0${n}:00Z`,
    updated_at: `2026-12-01T10:0${n}:00Z`,
  };
}

function proposal(q: Question, decidedBy: string | null = null): Proposal {
  return {
    id: q.proposal_id!,
    kind: "question",
    status: "draft",
    origin: "ai",
    proposed_by: q.created_by,
    target_id: q.id,
    course_id: COURSE,
    module_id: MODULE,
    question: q,
    created_at: q.created_at,
    decided_by: decidedBy,
    medical_review: PENDING,
  };
}

const auth = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../knowledge/PageViewer", () => ({
  default: ({ versionId, page }: { versionId: string; page: number }) => <div data-testid="viewer">{`${versionId}#${page}`}</div>,
}));
vi.mock("../knowledge/useKnowledgeGet", () => ({
  useKnowledgeGet: () => ({ state: "ready", data: { document_title: "Paraugs: Dokuments", page_count: 6 }, reload: () => undefined }),
}));

let queue: Proposal[];

beforeEach(() => {
  queue = [proposal(question(1), "zs-owner"), proposal(question(2))];
  auth.get.mockImplementation(async (path: string) => {
    if (path.startsWith("/v1/proposals?")) return queue;
    throw new ApiError(404, "not found");
  });
  auth.post.mockResolvedValue({});
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

async function open() {
  render(<MedicalReviewPage />);
  await screen.findByRole("heading", { level: 2, name: "Jautājums 1" });
}

describe("medical review queue", () => {
  it("is a page for the medical reviewer alone (PRN-07)", () => {
    const route = routes.find((r) => r.path === "/medical-review")!;
    expect(visibleTo(route, ["medical_reviewer"])).toBe(true);
    for (const role of ["learner", "instructor", "content_owner", "admin"] as const) {
      expect(visibleTo(route, [role])).toBe(false);
    }
    const queueRoute = routes.find((r) => r.path === "/questions")!;
    expect(visibleTo(queueRoute, ["medical_reviewer"])).toBe(false);
  });

  it("asks core for the questions that wait for a medical review (ADR-0011)", async () => {
    await open();
    expect(auth.get).toHaveBeenCalledWith("/v1/proposals?kind=question&medical_review=pending");
    expect(screen.getByTestId("viewer").textContent).toBe(`${VERSION}#2`);
    expect(screen.getByText("Vajag medicīniskā recenzenta apstiprinājumu")).toBeTruthy();
  });

  it("says whether the content owner has approved already", async () => {
    await open();
    expect(screen.getByText(/Jūsu apstiprinājums publicē jautājumu/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: /Jautājums 2/ }));
    expect(await screen.findByText(/vēl nav apstiprinājusi/)).toBeTruthy();
  });

  it("gives the medical approval, never the content owner's, and moves on (CNT-03, PRN-07)", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Apstiprināt medicīniski" }));
    await waitFor(() => expect(auth.post).toHaveBeenCalledWith("/v1/proposals/p-1/medical-approval", {}));
    expect(auth.post).not.toHaveBeenCalledWith("/v1/proposals/p-1/approve", expect.anything());
    expect(await screen.findByRole("heading", { level: 2, name: "Jautājums 2" })).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe("Apstiprinājums ierakstīts.");
  });

  it("offers no edit, no discard, and no content owner's approval", async () => {
    await open();
    const detail = screen.getByRole("region", { name: "Jautājums" });
    expect(within(detail).queryByRole("button", { name: "Labot" })).toBeNull();
    expect(within(detail).queryByRole("button", { name: "Atmest" })).toBeNull();
    expect(within(detail).queryByRole("button", { name: "Apstiprināt" })).toBeNull();
  });

  it("rejects after a confirmation", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Noraidīt" }));
    await userEvent.click(screen.getByRole("button", { name: "Jā, noraidīt" }));
    await waitFor(() => expect(auth.post).toHaveBeenCalledWith("/v1/proposals/p-1/reject", {}));
    expect(await screen.findByRole("heading", { level: 2, name: "Jautājums 2" })).toBeTruthy();
  });

  it("says why one person cannot give both approvals", async () => {
    auth.post.mockRejectedValue(new ApiError(409, "conflict", { code: "same_approver" }));
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Apstiprināt medicīniski" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/Viens cilvēks nevar dot abus apstiprinājumus/);
  });

  it("says when nothing waits", async () => {
    queue = [];
    render(<MedicalReviewPage />);
    expect(await screen.findByText("Neviens jautājums negaida medicīnisko pārbaudi.")).toBeTruthy();
  });
});
