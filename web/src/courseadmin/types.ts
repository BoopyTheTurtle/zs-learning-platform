// Shapes of the course admin operations in contracts/core.openapi.yaml: POST
// /v1/modules/{id}/question-drafts (QuestionDraftResult) and the publication proposals.
import type { GenerationInfo, Proposal } from "../questions/types";

export type RejectCode = "source_page_missing" | "quote_not_found" | "expected_points_missing" | "malformed";

export interface QuestionDraftResult {
  proposals: Proposal[];
  rejected: { code: RejectCode; count: number }[];
  generation: GenerationInfo;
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
