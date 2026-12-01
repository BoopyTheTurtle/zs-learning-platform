// The owner's question queue (CNT-02, CNT-03, ADR-0015) against a stubbed core: no network, and the
// page viewer stubbed so no blob URLs are needed. What core does with an approval (the audit event,
// the learner-side filter) belongs to core's tests; here the page must ask for the right operation.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "../i18n";
import { ApiError } from "../auth/api";
import type { GradeExample, Proposal, Question } from "../questions/types";
import { invalidReason } from "../questions/QuestionEditor";
import { routes, visibleTo } from "../routes";
import QuestionQueuePage from "./QuestionQueuePage";

const COURSE = "c0000000-0000-4000-8000-000000000001";
const MODULE_1 = "a0000000-0000-4000-8000-000000000001";
const MODULE_2 = "a0000000-0000-4000-8000-000000000002";
const VERSION = "a1000000-0000-4000-8000-000000000001";

function question(n: number, over: Partial<Question> = {}): Question {
  return {
    id: `q-${n}`,
    module_id: MODULE_1,
    version: 1,
    status: "draft",
    origin: "ai",
    proposal_id: `p-${n}`,
    type: "single",
    critical: false,
    tier: "CLS",
    text: { lv: `Jautājums ${n}`, en: `Question ${n}` },
    explanation: { lv: `Paskaidrojums ${n}` },
    options: [
      { id: "a", text: { lv: "Pareizā atbilde", en: "Right" }, correct: true },
      { id: "b", text: { lv: "Nepareizā atbilde" }, correct: false },
    ],
    source: { document_id: "d-1", version_id: VERSION, page: n + 1 },
    topics: [],
    generation: { model: "sample-model", provider: "sample", locality: "local" },
    created_by: "service:drafter",
    created_at: `2026-10-29T10:0${n}:00Z`,
    updated_at: `2026-10-29T10:0${n}:00Z`,
    ...over,
  };
}

function proposal(q: Question, courseId = COURSE): Proposal {
  return {
    id: q.proposal_id!,
    kind: "question",
    status: "draft",
    origin: q.origin,
    proposed_by: q.created_by,
    target_id: q.id,
    course_id: courseId,
    module_id: q.module_id,
    question: q,
    created_at: q.created_at,
  };
}

const auth = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  del: vi.fn(),
}));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../knowledge/PageViewer", () => ({
  default: ({ versionId, page }: { versionId: string; page: number }) => (
    <div data-testid="viewer">{`${versionId}#${page}`}</div>
  ),
}));
vi.mock("../knowledge/useKnowledgeGet", () => ({
  useKnowledgeGet: () => ({ state: "ready", data: { document_title: "Paraugs: Dokuments", page_count: 6 }, reload: () => undefined }),
}));

let drafts: Proposal[];
let examples: GradeExample[];

function example(n: number): GradeExample {
  return {
    id: `ex-${n}`,
    question_id: "q-2",
    question_version: 1,
    answer_text: `Slenga atbilde ${n}`,
    points: [{ text: "Pirmais punkts", covered: true, weight: 1 }],
    score: 1,
    verdict: "correct",
    classification: n === 1 ? "restricted" : "public",
    graded_by: "zs-instructor1",
    grade_id: `g-${n}`,
    created_at: `2026-12-01T10:0${n}:00Z`,
  };
}

beforeEach(() => {
  examples = [];
  drafts = [
    proposal(question(1)),
    proposal(question(2, { origin: "human", generation: undefined, type: "free_text", options: undefined, expected_points: [{ lv: "Pirmais punkts" }], grader: "ai" })),
    proposal(question(3, { module_id: MODULE_2, version: 2 })),
  ];
  auth.get.mockImplementation(async (path: string) => {
    if (path === "/v1/catalog/courses") return [{ id: COURSE, title: { lv: "Paraugkurss", en: "Sample course" } }];
    if (path === `/v1/courses/${COURSE}`) {
      return {
        id: COURSE,
        title: { lv: "Paraugkurss", en: "Sample course" },
        modules: [
          { id: MODULE_1, position: 1, title: { lv: "Pirmais modulis", en: "First" } },
          { id: MODULE_2, position: 2, title: { lv: "Otrais modulis", en: "Second" } },
        ],
      };
    }
    if (path.startsWith("/v1/questions/q-2/examples")) return examples;
    if (path.startsWith("/v1/proposals?")) {
      const query = new URLSearchParams(path.split("?")[1]);
      return drafts.filter((p) => !query.get("module_id") || p.module_id === query.get("module_id"));
    }
    throw new ApiError(404, "not found");
  });
  auth.post.mockResolvedValue({});
  auth.patch.mockImplementation(async (_path: string, body: Record<string, unknown>) => ({ ...question(1), ...body }));
  auth.del.mockResolvedValue(undefined);
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

async function open() {
  render(<QuestionQueuePage />);
  await screen.findByRole("heading", { level: 2, name: "Jautājums 1" });
}

describe("question queue", () => {
  it("lists the drafts per module and asks core for question drafts only (CNT-02)", async () => {
    await open();
    expect(auth.get).toHaveBeenCalledWith("/v1/proposals?kind=question&status=draft");
    expect(await screen.findByRole("heading", { name: /Pirmais modulis/ })).toBeTruthy();
    expect(await screen.findByRole("heading", { name: /Otrais modulis/ })).toBeTruthy();
    expect(screen.getByText("3 jautājumi")).toBeTruthy();
  });

  it("opens on the course and module named in the URL, as the course admin page links it", async () => {
    window.history.pushState({}, "", `/questions?course=${COURSE}&module=${MODULE_2}`);
    try {
      render(<QuestionQueuePage />);
      await screen.findByRole("heading", { level: 2, name: "Jautājums 3" });
      expect(auth.get).toHaveBeenCalledWith(`/v1/proposals?kind=question&status=draft&course_id=${COURSE}&module_id=${MODULE_2}`);
      expect(screen.queryByRole("heading", { level: 2, name: "Jautājums 1" })).toBeNull();
    } finally {
      window.history.pushState({}, "", "/");
    }
  });

  it("shows the AI-drafted label, the version, and the source page beside the question (CNT-03)", async () => {
    await open();
    const detail = screen.getByRole("region", { name: "Jautājums" });
    expect(within(detail).getByText("MI sagatavots melnraksts")).toBeTruthy();
    expect(within(detail).getByText("1. versija")).toBeTruthy();
    expect(within(detail).getByText(/Paraugs: Dokuments, 2\. lpp\./)).toBeTruthy();
    expect(screen.getByTestId("viewer").textContent).toBe(`${VERSION}#2`);
    // The correct option is marked.
    expect(within(detail).getByText("Pareizā atbilde").closest("li")?.className).toContain("correct");
  });

  it("switches the source page with the question", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: /Jautājums 3/ }));
    expect(await screen.findByRole("heading", { level: 2, name: "Jautājums 3" })).toBeTruthy();
    expect(screen.getByTestId("viewer").textContent).toBe(`${VERSION}#4`);
    expect(screen.getByText("2. versija", { selector: ".qq-badges .badge" })).toBeTruthy();
  });

  it("shows expected points and the grader of a free-text draft", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: /Jautājums 2/ }));
    expect(await screen.findByText("Pirmais punkts")).toBeTruthy();
    expect(screen.getByText(/Vērtē: MI/)).toBeTruthy();
    expect(screen.getByText("Cilvēka rakstīts")).toBeTruthy();
  });

  it("approves through the proposal and moves on to the next draft (ADR-0015)", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Apstiprināt" }));
    await waitFor(() => expect(auth.post).toHaveBeenCalledWith("/v1/proposals/p-1/approve", {}));
    expect(await screen.findByRole("heading", { level: 2, name: "Jautājums 2" })).toBeTruthy();
    expect(screen.queryByRole("heading", { level: 2, name: "Jautājums 1" })).toBeNull();
    expect(screen.getByText("2 jautājumi")).toBeTruthy();
  });

  it("keeps a draft a draft when the owner edits it: PATCH, no approval (CNT-02)", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Labot" }));
    const text = screen.getByLabelText("Jautājuma teksts");
    await userEvent.clear(text);
    await userEvent.type(text, "Labots jautājums");
    await userEvent.click(screen.getByRole("button", { name: "Saglabāt" }));

    await waitFor(() => expect(auth.patch).toHaveBeenCalledTimes(1));
    const [path, body] = auth.patch.mock.calls[0] as [string, { text: { lv: string; en?: string }; options: unknown[] }];
    expect(path).toBe("/v1/questions/q-1");
    // The English text and the option ids stay as they were.
    expect(body.text).toEqual({ lv: "Labots jautājums", en: "Question 1" });
    expect(body.options[0]).toMatchObject({ id: "a", correct: true, text: { lv: "Pareizā atbilde", en: "Right" } });
    expect(auth.post).not.toHaveBeenCalled();
    expect(await screen.findByText(/paliek melnraksts/)).toBeTruthy();
    expect(screen.getByText("3 jautājumi")).toBeTruthy();
  });

  it("LRN-14 gives an expected point a weight from 1 to 10 and saves it", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: /Jautājums 2/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Labot" }));
    const weight = screen.getByLabelText("1. punkta svars (1 līdz 10)") as HTMLInputElement;
    expect(weight.value).toBe("1");
    expect([weight.min, weight.max]).toEqual(["1", "10"]);
    await userEvent.clear(weight);
    await userEvent.type(weight, "3");
    await userEvent.click(screen.getByRole("button", { name: "Saglabāt" }));
    await waitFor(() => expect(auth.patch).toHaveBeenCalledTimes(1));
    const [, body] = auth.patch.mock.calls[0] as [string, { expected_points: unknown[] }];
    expect(body.expected_points).toEqual([{ lv: "Pirmais punkts", weight: 3 }]);
  });

  it("LRN-14 keeps a weight inside 1 to 10 whatever is typed", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: /Jautājums 2/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Labot" }));
    const weight = screen.getByLabelText("1. punkta svars (1 līdz 10)") as HTMLInputElement;
    await userEvent.clear(weight);
    await userEvent.type(weight, "40");
    await userEvent.click(screen.getByRole("button", { name: "Saglabāt" }));
    await waitFor(() => expect(auth.patch).toHaveBeenCalledTimes(1));
    const [, body] = auth.patch.mock.calls[0] as [string, { expected_points: { weight: number }[] }];
    expect(body.expected_points[0].weight).toBe(10);
  });

  it("LRN-14 shows the weight of a point that counts more than one", async () => {
    drafts[1].question!.expected_points = [{ lv: "Pirmais punkts", weight: 3 }, { lv: "Otrais punkts", weight: 1 }];
    await open();
    await userEvent.click(screen.getByRole("button", { name: /Jautājums 2/ }));
    expect(await screen.findByText("svars 3")).toBeTruthy();
    expect(screen.queryByText("svars 1")).toBeNull();
  });

  it("PRN-08 lists the confirmed examples of a free-text question with the instructor and the class", async () => {
    examples = [example(2), example(1)];
    await open();
    await userEvent.click(screen.getByRole("button", { name: /Jautājums 2/ }));
    const section = await screen.findByRole("region", { name: "Apstiprinātie piemēri" });
    expect(auth.get).toHaveBeenCalledWith("/v1/questions/q-2/examples?lang=lv");
    const rows = within(section).getAllByText(/Slenga atbilde/).map((e) => e.textContent);
    expect(rows).toEqual(["Slenga atbilde 2", "Slenga atbilde 1"]);
    expect(within(section).getAllByText(/zs-instructor1/)).toHaveLength(2);
    expect(within(section).getByText("Īsta izglītojamā atbilde: tikai lokālajam modelim")).toBeTruthy();
    expect(within(section).getAllByText("Minēts:")).toHaveLength(2);
  });

  it("PRN-08 removes an example the owner deletes", async () => {
    examples = [example(2), example(1)];
    await open();
    await userEvent.click(screen.getByRole("button", { name: /Jautājums 2/ }));
    const section = await screen.findByRole("region", { name: "Apstiprinātie piemēri" });
    const row = within(section).getByText("Slenga atbilde 1").closest("li")!;
    await userEvent.click(within(row).getByRole("button", { name: "Dzēst piemēru" }));
    await waitFor(() => expect(auth.del).toHaveBeenCalledWith("/v1/questions/q-2/examples/ex-1"));
    await waitFor(() => expect(screen.queryByText("Slenga atbilde 1")).toBeNull());
    expect(screen.getByText("Slenga atbilde 2")).toBeTruthy();
  });

  it("PRN-08 shows no example section for a question without examples, and asks for none on a choice question", async () => {
    await open();
    expect(screen.queryByRole("region", { name: "Apstiprinātie piemēri" })).toBeNull();
    expect(auth.get.mock.calls.some(([path]) => String(path).includes("/examples"))).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: /Jautājums 2/ }));
    await waitFor(() => expect(auth.get).toHaveBeenCalledWith("/v1/questions/q-2/examples?lang=lv"));
    expect(screen.queryByRole("region", { name: "Apstiprinātie piemēri" })).toBeNull();
  });

  it("sets the level of a draft through the edit form and sends only what changed", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Labot" }));
    const level = screen.getByLabelText("Līmenis (Blūma taksonomija)") as HTMLSelectElement;
    expect(level.value).toBe(""); // the fixture question has no level
    await userEvent.selectOptions(level, "3");
    await userEvent.click(screen.getByRole("button", { name: "Saglabāt" }));

    await waitFor(() => expect(auth.patch).toHaveBeenCalledTimes(1));
    const [, body] = auth.patch.mock.calls[0] as [string, { level?: number | null }];
    expect(body.level).toBe(3);
  });

  it("moves the correct mark between the options of a single-choice draft", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Labot" }));
    await userEvent.click(screen.getByLabelText("2. variants ir pareizs"));
    expect((screen.getByLabelText("1. variants ir pareizs") as HTMLInputElement).checked).toBe(false);
    expect((screen.getByLabelText("2. variants ir pareizs") as HTMLInputElement).checked).toBe(true);
    await userEvent.click(screen.getByRole("button", { name: "Saglabāt" }));
    await waitFor(() => expect(auth.patch).toHaveBeenCalledTimes(1));
    const body = auth.patch.mock.calls[0][1] as { options: { id: string; correct: boolean }[] };
    expect(body.options.map((o) => [o.id, o.correct])).toEqual([["a", false], ["b", true]]);
  });

  it("refuses to save a draft with an empty option, and says why", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Labot" }));
    await userEvent.clear(screen.getByLabelText("2. varianta teksts"));
    await userEvent.click(screen.getByRole("button", { name: "Saglabāt" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/Vajag vismaz divus/);
    expect(auth.patch).not.toHaveBeenCalled();
  });

  it("discards a draft after one confirmation (DELETE)", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Atmest" }));
    expect(auth.del).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Jā, atmest" }));
    await waitFor(() => expect(auth.del).toHaveBeenCalledWith("/v1/questions/q-1"));
    expect(await screen.findByRole("heading", { level: 2, name: "Jautājums 2" })).toBeTruthy();
  });

  it("keeps a question that core refuses to discard and says why", async () => {
    auth.del.mockRejectedValue(new ApiError(409, "Conflict", { code: "question_in_use" }));
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Atmest" }));
    await userEvent.click(screen.getByRole("button", { name: "Jā, atmest" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/nevar atmest/);
    expect(screen.getByRole("heading", { level: 2, name: "Jautājums 1" })).toBeTruthy();
  });

  it("approves the selected drafts and reports the one that failed", async () => {
    auth.post.mockImplementation(async (path: string) => {
      if (path === "/v1/proposals/p-2/approve") throw new ApiError(422, "Unprocessable", { detail: "the source page does not exist" });
      return {};
    });
    await open();
    await userEvent.click(screen.getByRole("checkbox", { name: /Atlasīt: Jautājums 1/ }));
    await userEvent.click(screen.getByRole("checkbox", { name: /Atlasīt: Jautājums 2/ }));
    await userEvent.click(screen.getByRole("button", { name: "Apstiprināt atlasītos (2)" }));

    expect(await screen.findByText("Apstiprināti: 1. Neizdevās: 1.")).toBeTruthy();
    expect(auth.post).toHaveBeenCalledWith("/v1/proposals/p-1/approve", {});
    expect(auth.post).toHaveBeenCalledWith("/v1/proposals/p-2/approve", {});
    expect(screen.queryByRole("button", { name: /Jautājums 1$/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Jautājums 2/ }).textContent).toMatch(/nevar apstiprināt/i);
  });

  it("selects every draft and leaves the bulk button off until something is selected", async () => {
    await open();
    const bulk = screen.getByRole("button", { name: "Apstiprināt atlasītos" }) as HTMLButtonElement;
    expect(bulk.disabled).toBe(true);
    await userEvent.click(screen.getByRole("checkbox", { name: "Atlasīt visus" }));
    expect((screen.getByRole("button", { name: "Apstiprināt atlasītos (3)" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("filters by course and module through the proposals query", async () => {
    await open();
    await userEvent.selectOptions(screen.getByLabelText("Kurss"), COURSE);
    await waitFor(() => expect(auth.get).toHaveBeenCalledWith(`/v1/proposals?kind=question&status=draft&course_id=${COURSE}`));
    const module = screen.getByLabelText("Modulis") as HTMLSelectElement;
    await waitFor(() => expect(module.disabled).toBe(false));
    await userEvent.selectOptions(module, MODULE_2);
    await waitFor(() =>
      expect(auth.get).toHaveBeenCalledWith(`/v1/proposals?kind=question&status=draft&course_id=${COURSE}&module_id=${MODULE_2}`),
    );
    expect(await screen.findByRole("heading", { level: 2, name: "Jautājums 3" })).toBeTruthy();
    expect(screen.getByText("1 jautājums")).toBeTruthy();
  });

  it("says so when no draft waits", async () => {
    drafts = [];
    render(<QuestionQueuePage />);
    expect(await screen.findByText("Neapstiprinātu jautājumu nav.")).toBeTruthy();
  });

  it("shows an error when the queue cannot load", async () => {
    auth.get.mockImplementation(async (path: string) => {
      if (path.startsWith("/v1/proposals")) throw new ApiError(500, "boom");
      return [];
    });
    render(<QuestionQueuePage />);
    expect((await screen.findByRole("alert")).textContent).toMatch(/Radās kļūda/);
  });
});

describe("medical review in a safety-critical course (ADR-0011, #244)", () => {
  const pending = { required: true, state: "pending" as const, approved_by: null, approved_at: null, question_version: null };

  it("ADR-0011 keeps an approved AI draft in the queue until the medical reviewer approves it", async () => {
    drafts[0] = { ...drafts[0], medical_review: pending };
    auth.post.mockResolvedValueOnce({ ...drafts[0], decided_by: "zs-owner1" });
    await open();
    const detail = screen.getByRole("region", { name: "Jautājums" });
    expect(within(detail).getByText(/tikai pēc diviem apstiprinājumiem/)).toBeTruthy();
    await userEvent.click(within(detail).getByRole("button", { name: "Apstiprināt" }));
    await waitFor(() => expect(auth.post).toHaveBeenCalledWith("/v1/proposals/p-1/approve", {}));
    expect(await screen.findByText(/kad to apstiprinās arī medicīniskais recenzents/)).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: "Jautājums 1" })).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Jautājums" })).queryByRole("button", { name: "Apstiprināt" })).toBeNull();
    expect(screen.getByText("3 jautājumi")).toBeTruthy();
  });

  it("CNT-03 leaves a draft that waits for the medical reviewer out of a bulk approval", async () => {
    drafts[0] = { ...drafts[0], medical_review: pending, decided_by: "zs-owner1" };
    await open();
    await userEvent.click(screen.getByLabelText("Atlasīt visus"));
    await userEvent.click(screen.getByRole("button", { name: /Apstiprināt atlasītos/ }));
    await waitFor(() => expect(auth.post).toHaveBeenCalledTimes(2));
    expect(auth.post).not.toHaveBeenCalledWith("/v1/proposals/p-1/approve", {});
  });

  it("PRN-07 says why one person cannot give both approvals", async () => {
    drafts[0] = { ...drafts[0], medical_review: pending };
    auth.post.mockRejectedValueOnce(new ApiError(409, "Conflict", { code: "same_approver" }));
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Apstiprināt" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/Viens cilvēks nevar dot abus apstiprinājumus/);
  });

  it("CNT-03 shows no medical mark on a hand-written draft", async () => {
    await open();
    expect(screen.queryByText("Vajag medicīniskā recenzenta apstiprinājumu")).toBeNull();
  });
});

describe("who sees the queue (SEC-19)", () => {
  const route = routes.find((r) => r.path === "/questions")!;

  it("is a page of the content owner and nobody else", () => {
    expect(visibleTo(route, ["content_owner"])).toBe(true);
    expect(visibleTo(route, ["learner"])).toBe(false);
    expect(visibleTo(route, ["instructor"])).toBe(false);
    expect(visibleTo(route, ["admin"])).toBe(false);
  });

  it("is in the desk navigation", () => {
    expect(route.desk).toBe(true);
  });
});

describe("edit rules (CNT-02)", () => {
  const two = (a: boolean, b: boolean) => [
    { text: "A", correct: a },
    { text: "B", correct: b },
  ];

  it("accepts a well-formed draft of each type", () => {
    expect(invalidReason("single", "Q", two(true, false), [])).toBeNull();
    expect(invalidReason("multi", "Q", two(true, true), [])).toBeNull();
    expect(invalidReason("free_text", "Q", [], ["Punkts"])).toBeNull();
  });

  it("names the first rule a draft breaks", () => {
    expect(invalidReason("single", " ", two(true, false), [])).toBe("text");
    expect(invalidReason("single", "Q", [{ text: "A", correct: true }], [])).toBe("options");
    expect(invalidReason("single", "Q", [{ text: "A", correct: true }, { text: " ", correct: false }], [])).toBe("options");
    expect(invalidReason("multi", "Q", two(false, false), [])).toBe("correct");
    expect(invalidReason("single", "Q", two(true, true), [])).toBe("single");
    expect(invalidReason("free_text", "Q", [], [" "])).toBe("points");
  });
});
