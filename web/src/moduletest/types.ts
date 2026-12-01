// Shapes of the module test API (contracts/core.openapi.yaml: Test, TestAttempt, TestAttemptResult).

export type QuestionType = "single" | "multi" | "free_text";

export interface Module {
  id: string;
  course_id: string;
  title: { lv: string; en: string };
  document_id: string;
  version_id: string;
  page_count: number | null;
  test_id: string;
}

export interface TestInfo {
  id: string;
  module_id: string | null;
  pass_mark_percent: number;
  max_attempts: number | null;
  question_count: number;
}

/** Why practice drew a question (contract: PracticeReason). */
export type PracticeReason = "weak_topic" | "your_level" | "stretch";

export interface TestQuestion {
  id: string;
  version: number;
  type: QuestionType;
  text: string;
  options: { id: string; text: string }[];
  /** Practice attempts only. */
  reason?: PracticeReason | null;
  /** Practice attempts only: the level the draw counted the question at. */
  level?: number | null;
  /** Free text: the most characters the answer may hold, from core's configuration. */
  answer_max_chars?: number | null;
}

/** Whether the answer covers one expected point (contract: PointJudgement). */
export interface PointJudgement {
  text: string;
  covered: boolean;
  weight: number;
}

export interface Grade {
  evaluated_by: "rule" | "ai" | "human";
  reason?: string;
  /** An AI grade: the passage of the source page it relied on, and that page. */
  quote?: string;
  source_page?: number;
  /** The judgement per expected point; a learner gets it after submit only. */
  points?: PointJudgement[];
  comment?: string | null;
  graded_by?: string;
}

export interface SourceRef {
  document_id: string;
  version_id: string;
  page: number;
}

export interface GradedAnswer {
  answer_id: string;
  question_id: string;
  type: QuestionType;
  answer: { option_ids?: string[]; text?: string };
  /** True only at full score; null while the answer awaits a human. */
  correct: boolean | null;
  /** The share of the answer that is right, 0 to 1; null while it awaits a human. */
  score?: number | null;
  correct_option_ids?: string[];
  explanation?: string;
  source: SourceRef;
  grade: Grade | null;
  /** The hint steps taken before a practice answer, ascending; none outside practice. */
  hints_used?: number[];
  /** True when the learner saw hint step 3, the approved explanation, before answering. */
  assisted?: boolean;
  review: {
    state: "none" | "awaiting_human" | "requested" | "resolved";
    reason?: string | null;
    /** What the learner wrote with the review request; null or absent when nothing. */
    note?: string | null;
  };
}

export interface ModuleProgress {
  module_id: string;
  status: "not_started" | "in_progress" | "completed";
}

export interface TestResult {
  attempt_id: string;
  number: number;
  status: "final" | "awaiting_review";
  total: number;
  correct: number;
  /** The sum of the answers' scores; null while an answer awaits a human. */
  score?: number | null;
  /** `score` over `total`. Null while an answer awaits a human. */
  score_percent: number | null;
  /** Null for a practice attempt. */
  pass_mark_percent: number | null;
  passed: boolean | null;
  pending_answers: number;
  answers: GradedAnswer[];
  module_progress?: ModuleProgress;
}

export interface TestAttempt {
  id: string;
  /** Null for a practice attempt, which belongs to no test. */
  test_id: string | null;
  kind?: "module" | "final" | "practice";
  module_id?: string | null;
  course_id?: string;
  number: number;
  state: "open" | "submitted";
  attempts_left: number | null;
  questions: TestQuestion[];
  /** Practice attempts only: the feedback of the questions answered so far. */
  practice_answers?: GradedAnswer[];
  result?: TestResult;
}

/** One hint on a practice question (contract: Hint). `step` decides which fields hold a value. */
export interface Hint {
  step: number;
  origin: "approved_content" | "ai";
  topics: string[];
  outcome: string | null;
  text: string | null;
  source: SourceRef | null;
  explanation: string | null;
  assisted: boolean;
  generation?: { model: string; provider: string; locality: string };
}

/** The answer to one practice question, with where the session stands (contract: PracticeFeedback). */
export interface PracticeFeedback {
  answer: GradedAnswer;
  state: "open" | "submitted";
  remaining: number;
  level: number;
}

/** What a learner has entered so far, by question id. */
export type Entry = { option_ids: string[] } | { text: string };
export type Entries = Record<string, Entry>;

export function isAnswered(entry: Entry | undefined): boolean {
  if (!entry) return false;
  if ("text" in entry) return entry.text.trim() !== "";
  return entry.option_ids.length > 0;
}
