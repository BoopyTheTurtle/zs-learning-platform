// Shapes of GET /v1/courses/{id}/question-stats and GET /v1/questions/{id}/stats
// (contracts/core.openapi.yaml). No learner appears in any of them.

export interface OptionShare {
  option_id: string;
  correct: boolean;
  chosen: number;
  share_percent: number | null;
}

export interface QuestionVersionStats {
  /** Null in `totals`. */
  version: number | null;
  answers: number;
  misses: number;
  miss_rate_percent: number | null;
  awaiting_grade: number;
  options: OptionShare[];
  ai_grades: number;
  ai_overrides: number;
  override_rate_percent: number | null;
  open_reports: number;
}

export interface QuestionStats {
  question_id: string;
  module_id: string;
  course_id: string;
  type: "single" | "multi" | "free_text";
  status: "draft" | "approved";
  current_version: number;
  totals: QuestionVersionStats;
  versions: QuestionVersionStats[];
}

export type StatsSort = "miss_rate" | "answers" | "open_reports" | "override_rate";

// Shapes of GET /v1/suggestions and its decisions (contracts/core.openapi.yaml). A suggestion
// points at something to fix; it edits nothing, and it holds no learner.
export type SuggestionKind = "high_miss_rate" | "ai_overridden" | "dead_distractor" | "unanswered_topic";
export type DismissReason = "not_a_problem" | "already_fixed" | "intended" | "too_few_answers" | "other";

export interface Suggestion {
  id: string;
  kind: SuggestionKind;
  status: "open" | "accepted" | "dismissed";
  target: {
    type: "question" | "topic";
    question_id?: string;
    question_version?: number;
    module_id?: string;
    course_id?: string;
    topic?: string;
    document_id?: string | null;
  };
  evidence: Record<string, number | string | Record<string, number>>;
  raised_at: string;
  decided_by: string | null;
  decided_at: string | null;
  dismiss_reason: DismissReason | null;
  note: string | null;
}
