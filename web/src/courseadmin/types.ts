// Shapes of the course admin operations in contracts/core.openapi.yaml: POST
// /v1/modules/{id}/question-drafts (QuestionDraftResult) and the publication proposals.
import type { GenerationInfo, Proposal } from "../questions/types";

export type RejectCode = "source_page_missing" | "quote_not_found" | "expected_points_missing" | "malformed";

export interface QuestionDraftResult {
  proposals: Proposal[];
  rejected: { code: RejectCode; count: number }[];
  generation: GenerationInfo;
}

/** How many questions of each status a module holds. */
export interface Counts {
  draft: number;
  approved: number;
}
