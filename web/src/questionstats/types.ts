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
