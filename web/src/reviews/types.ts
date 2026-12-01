// Shapes of the human-review operations in contracts/core.openapi.yaml
// (POST /v1/answers/{id}/review-requests, GET /v1/review-queue, POST /v1/answers/{id}/grades).

export type Bilingual = { lv: string; en: string };

export type ReviewReason = "grader_human" | "ai_off" | "ai_unverified" | "learner_request";

export interface ReviewState {
  state: "none" | "awaiting_human" | "requested" | "resolved";
  reason?: ReviewReason | null;
  /** What the learner wrote with the review request; null or absent when nothing. */
  note?: string | null;
}

export const REVIEW_NOTE_MAX = 500;

export interface QueueGrade {
  id: string;
  evaluated_by: "rule" | "ai" | "human";
  verdict: "correct" | "incorrect";
  /** The share of the answer that is right, 0 to 1. */
  score?: number;
  /** The judgement per expected point, of the AI or of an instructor. */
  points?: { text: string; covered: boolean; weight: number }[];
  graded_at: string;
  current: boolean;
  reason?: string;
  quote?: string;
  source_page?: number;
  graded_by?: string;
  comment?: string | null;
}

export interface ReviewItem {
  answer_id: string;
  review: ReviewState;
  /** A pseudonymous ID, never a name (SEC-18). */
  learner_id: string;
  group_id: string;
  course: { id: string; title: Bilingual };
  module: { id: string; title: Bilingual };
  question: {
    id: string;
    type: "single" | "multi" | "free_text";
    text: Bilingual;
    explanation: Bilingual;
    options?: { id: string; text: Bilingual; correct: boolean }[];
    expected_points?: (Bilingual & { weight?: number })[];
    grader: "ai" | "human";
    source: { document_id: string; version_id: string; page: number };
  };
  answer: { option_ids?: string[]; text?: string };
  /** The current grade, or null while no grade exists. */
  grade: QueueGrade | null;
  grade_history: QueueGrade[];
  requested_at: string;
  resolved_at: string | null;
}

export const COMMENT_MAX = 1000;
