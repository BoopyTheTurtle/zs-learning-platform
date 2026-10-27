// Shapes of the lesson test API (contracts/core.openapi.yaml: attempts, submit, progress).

export interface Area {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface QuestionOption {
  id: string;
  text: string;
  area?: Area;
}

export interface QuizQuestion {
  id: string;
  version: number;
  type: "single_choice" | "true_false" | "order" | "tap_on_picture";
  text: string;
  options: QuestionOption[];
  image?: { url: string };
}

/** What a learner sends for one question; the shape follows the question type. */
export type Answer = { option: string } | { value: boolean } | { order: string[] } | { zone: string };
export type Answers = Record<string, Answer>;

export type BlockName = "key_point" | "explanation" | "steps" | "picture" | "common_mistake" | "remember";

export interface Feedback {
  question_id: string;
  question_version: number;
  correct: boolean;
  critical: boolean;
  explanation: string;
  source: { doc: string; date: string; section: string };
  /** Where to read about it. With `source`, the context for a later "explain this" action. */
  lesson_id: string;
  /** The lesson blocks the question tests; empty means the whole lesson. */
  blocks: BlockName[];
}

export interface MissedPart {
  lesson_id: string;
  lesson_version: number;
  whole_lesson: boolean;
  blocks: {
    key_point?: string;
    explanation?: string;
    steps?: string[];
    picture?: { path: string; alt: string };
    common_mistake?: string;
    remember?: string;
  };
  question_ids: string[];
}

export interface LessonProgress {
  lesson_id: string;
  module_id: string;
  title: string;
  status: "not_started" | "in_progress" | "passed";
  locked: boolean;
  attempts: number;
  last_score_percent: number | null;
  passed_at: string | null;
}

export interface AttemptResult {
  attempt_id: string;
  correct: number;
  total: number;
  score_percent: number;
  pass_mark_percent: number; // the mark this attempt was held to; a retry has its own
  critical_missed: number;
  passed: boolean;
  rules: {
    pass_mark_percent: number;
    critical_must_pass: boolean;
    retry_questions: number;
    retry_pass_mark_percent: number;
  };
  feedback: Feedback[];
  progress: LessonProgress;
  next_lesson?: { id: string; title: string };
  missed_part?: MissedPart | null;
  retry?: {
    attempt: Attempt;
    requested: number;
    new_questions: number;
    pool_too_small: boolean;
  };
}

export interface Attempt {
  id: string;
  lesson_id: string;
  lesson_version: number;
  kind: "first" | "retry";
  number: number;
  state: "open" | "submitted";
  questions: QuizQuestion[];
  missed_part?: MissedPart | null;
  result?: AttemptResult;
}

export interface Progress {
  lessons: LessonProgress[];
  next_lesson_id: string | null;
}
