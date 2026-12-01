// The upload page (#254, DOC-01, DOC-04, NFR-01): the upload returns at once and the page follows
// the version through scan, extraction, rendering, and indexing. A failed stage shows its reason
// and a retry; the page offers the next step only after the last stage publishes. The document
// service is faked.
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import { ApiError } from "../auth/api";
import type { Ingestion, IngestionStage } from "../knowledge/types";
import UploadPage from "./UploadPage";

const auth = vi.hoisted(() => ({
  get: vi.fn(),
  knowledge: vi.fn(),
  hasRole: vi.fn(),
  user: { sub: "instructor1", roles: ["instructor"], clearance: "internal" },
}));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));

const VERSION = "b0000000-0000-4000-8000-000000000001";
const DOC = "d0000000-0000-4000-8000-000000000001";

const NAMES = ["scan", "extract", "render", "index"] as const;

function ingestion(state: Ingestion["state"], done: number, failed?: { code: string; message: string }, retryable = true): Ingestion {
  const stages: IngestionStage[] = NAMES.map((stage, i) => {
    const status = i < done ? "done" : failed && i === done ? "failed" : state === "running" && i === done ? "running" : "pending";
    return { stage, status, started_at: null, finished_at: null, error: status === "failed" ? (failed ?? null) : null };
  });
  return { state, stages, retryable: failed ? retryable : false };
}

function version(status: string, ing: Ingestion) {
  return { id: VERSION, document_id: DOC, version_number: 1, status, filename: "a.pdf", format: "pdf", size_bytes: 1024, page_count: null, chunk_count: 0, ingestion: ing };
}

const doc = { id: DOC, title: "Sardzes pamati", classification: "public", language: "lv", version_count: 1 };

/** What the service answers for GET /v1/versions/{id}, in order; the last answer repeats. */
let polls: ReturnType<typeof version>[];
let retried: number;

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  retried = 0;
  polls = [];
  auth.hasRole.mockImplementation((...wanted: string[]) => wanted.includes("instructor"));
  auth.get.mockImplementation(async (path: string) => {
    if (path === "/v1/groups") return [];
    throw new ApiError(404, "not found");
  });
  auth.knowledge.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path === "/v1/documents" && init?.method === "POST") return { document: doc, version: version("uploaded", ingestion("queued", 0)) };
    if (path === `/v1/versions/${VERSION}/ingestion/retry` && init?.method === "POST") {
      retried += 1;
      return version("processed", ingestion("queued", 3));
    }
    if (path === `/v1/versions/${VERSION}`) return polls.length > 1 ? polls.shift() : polls[0];
    throw new ApiError(404, "not found");
  });
});

afterEach(async () => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.clearAllMocks();
  await i18n.changeLanguage("lv");
});

async function upload(user: ReturnType<typeof userEvent.setup>) {
  const file = new File(["pdf"], "a.pdf");
  const original = FormData.prototype.get;
  vi.spyOn(FormData.prototype, "get").mockImplementation(function (this: FormData, name: string) {
    return name === "file" ? file : original.call(this, name);
  });
  render(
    <MemoryRouter>
      <UploadPage />
    </MemoryRouter>,
  );
  await user.type(screen.getByLabelText("Nosaukums"), "Sardzes pamati");
  await user.upload(screen.getByLabelText(/^Datne/), file);
  await user.selectOptions(screen.getByLabelText("Informācijas klasifikācija"), "public");
  await user.click(screen.getByRole("button", { name: "Augšupielādēt" }));
}

async function tick() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(2100);
  });
}

describe("the upload page follows the stages (DOC-01, NFR-01)", () => {
  it("NFR-01 shows the stages at once and the next step only after the last one publishes", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    polls = [version("scanned", ingestion("running", 1)), version("published", ingestion("done", 4))];
    await upload(user);
    const stages = await screen.findByRole("list");
    expect(within(stages).getAllByRole("listitem").map((li) => li.getAttribute("data-status"))).toEqual(["pending", "pending", "pending", "pending"]);
    expect(screen.getByText(/Fails gaida savu kārtu/)).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Izveidot kursu no šī dokumenta" })).toBeNull();

    await tick();
    await waitFor(() => expect(within(screen.getByRole("list")).getAllByRole("listitem").map((li) => li.getAttribute("data-status"))).toEqual(["done", "running", "pending", "pending"]));
    await tick();
    await waitFor(() => expect(within(screen.getByRole("list")).getAllByRole("listitem").map((li) => li.getAttribute("data-status"))).toEqual(["done", "done", "done", "done"]));
    expect(await screen.findByText(/ir augšupielādēts un publicēts/)).toBeTruthy();
    expect(screen.getByRole("link", { name: /kursu/ })).toBeTruthy();
  });

  it("DOC-01 shows a failed stage with its reason and retries it", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const failure = { code: "embedding_unavailable", message: "The embedding model is unavailable. Try again later." };
    polls = [version("processed", ingestion("failed", 3, failure))];
    await upload(user);
    await tick();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/Posms “Indeksēšana” neizdevās/);
    expect(alert.textContent).toMatch(/Iegulšanas modelis nav pieejams/);
    const stages = within(screen.getByRole("list")).getAllByRole("listitem");
    expect(stages.map((li) => li.getAttribute("data-status"))).toEqual(["done", "done", "done", "failed"]);

    polls = [version("published", ingestion("done", 4))];
    await user.click(within(alert).getByRole("button", { name: "Mēģināt vēlreiz" }));
    await waitFor(() => expect(retried).toBe(1));
    await tick();
    expect(await screen.findByText(/ir augšupielādēts un publicēts/)).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("DOC-04 offers no retry for a file that needs replacing", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const failure = { code: "malware_detected", message: "The malware scanner flagged this file." };
    polls = [version("uploaded", ingestion("failed", 0, failure, false))];
    await upload(user);
    await tick();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/Augšupielādējiet citu failu/);
    expect(within(alert).queryByRole("button")).toBeNull();
  });

  it("DOC-01 keeps asking after one poll fails", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    let calls = 0;
    const answer = auth.knowledge.getMockImplementation()!;
    auth.knowledge.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === `/v1/versions/${VERSION}`) {
        calls += 1;
        if (calls === 1) throw new ApiError(503, "unavailable");
        return version("published", ingestion("done", 4));
      }
      return answer(path, init);
    });
    await upload(user);
    await tick();
    await tick();
    expect(await screen.findByText(/ir augšupielādēts un publicēts/)).toBeTruthy();
    expect(calls).toBe(2);
  });
});
