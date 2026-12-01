// Shapes of the course admin operations in contracts/core.openapi.yaml: POST
// /v1/modules/{id}/question-drafts (QuestionDraftResult) and the publication proposals.
import type { GenerationInfo, Proposal } from "../questions/types";

export type RejectCode =
  | "source_page_missing"
  | "quote_not_found"
  | "expected_points_missing"
  | "malformed"
  | "duplicate"
  | "page_out_of_range";

export interface PageRange {
  first: number;
  last: number;
}

export interface QuestionDraftResult {
  proposals: Proposal[];
  rejected: { code: RejectCode; count: number }[];
  /** Each dropped draft, in the model's order (#240); absent from a result of an older core. */
  rejected_drafts?: { code: RejectCode; page: number | null; text: string | null }[];
  /** The page ranges sent to the model, one per call, and the requested pages with no text. */
  pages_sent?: PageRange[];
  pages_not_sent?: number[];
  generation: GenerationInfo;
}

/** `DraftingJob` of the contract: one run of question drafting (#242). */
export interface DraftingJob {
  id: string;
  module_id: string;
  kind: "questions";
  status: "queued" | "running" | "done" | "failed";
  request: QuestionDraftRequest | null;
  requested_by: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  progress: { ranges_total: number; ranges_done: number } | null;
  result: QuestionDraftResult | null;
  error: { code: "ai_disabled" | "ai_unavailable" | "interrupted" | "unknown_document" | "deck_not_readable" | "deck_empty" } | null;
}

/** `QuestionDraftRequest` of the contract: how to steer one drafting run. */
export interface QuestionDraftRequest {
  count?: number;
  free_text_count?: number;
  levels?: number[];
  pages?: PageRange;
  seed?: { question_id: string; direction: "similar" | "harder" | "easier" };
}

/** `FinalComposition` of the contract: picked questions, or so many drawn from each listed module. */
export type FinalComposition =
  | { mode: "pick"; question_ids: string[] }
  | { mode: "random_per_module"; per_module: { module_id: string; count: number }[] };

/** A final test as `GET /v1/tests/{id}` returns it (`Test` with `kind: final`). */
export interface FinalTest {
  id: string;
  course_id: string;
  kind: "final";
  pass_mark_percent: number;
  max_attempts: number | null;
  composition?: FinalComposition;
  /** Approved questions the test can draw on now. */
  question_count: number;
  /** Picked questions that are not approved at the moment; attempts skip them. */
  unavailable_question_ids?: string[];
}

/** How many questions of each status a module holds. */
export interface Counts {
  draft: number;
  approved: number;
}

/** `SummaryDraftResult` of the contract: POST /v1/modules/{id}/summary-drafts (#243). */
export interface SummaryDraftResult {
  proposal: Proposal | null;
  rejected: { item: "sentence" | "term"; code: string; page: number | null; text: string | null }[];
  pages_sent: PageRange[];
  generation: GenerationInfo;
}
