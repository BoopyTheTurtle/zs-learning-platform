// Shapes of the question and proposal operations in contracts/core.openapi.yaml
// (GET /v1/proposals, POST /v1/proposals/{id}/approve, PATCH and DELETE /v1/questions/{id}).

export interface Bilingual {
  lv: string;
  en?: string;
}

export type QuestionType = "single" | "multi" | "free_text";

/** One thing a correct written answer must contain; a point without a weight counts 1. */
export interface ExpectedPoint extends Bilingual {
  weight?: number;
}

export const WEIGHT_MIN = 1;
export const WEIGHT_MAX = 10;

export interface ChoiceOption {
  id: string;
  text: Bilingual;
  correct: boolean;
}

export interface SourceRef {
  document_id: string;
  version_id: string;
  /** Counts from 1; a slide in a deck. */
  page: number;
}

export interface GenerationInfo {
  model: string;
  model_version?: string | null;
  provider: string;
  prompt_version?: string | null;
  locality: "local" | "hosted_showcase";
}

/** The staff view of a question, with its correct answers. */
export interface Question {
  id: string;
  module_id: string;
  version: number;
  status: "draft" | "approved";
  origin: "human" | "ai";
  proposal_id?: string | null;
  type: QuestionType;
  critical: boolean;
  tier: "CLS" | "medic";
  /** Cognitive level after Bloom: 1 remember, 2 understand, 3 apply. Null or absent when unset. */
  level?: QuestionLevel | null;
  text: Bilingual;
  explanation: Bilingual;
  options?: ChoiceOption[];
  expected_points?: ExpectedPoint[];
  grader?: "ai" | "human";
  source: SourceRef;
  topics: string[];
  generation?: GenerationInfo;
  created_by: string;
  created_at: string;
  updated_at: string;
  approved_by?: string | null;
  approved_at?: string | null;
}

/** One sentence of a module summary and the quote that carries it (`SummarySentence`). */
export interface SummarySentence {
  /** Null in a safety-critical course: the quote is the sentence (ADR-0011). */
  text: Bilingual | null;
  quote: string;
  page: number;
}

export interface KeyTerm {
  term: Bilingual;
  definition: Bilingual | null;
  quote: string;
  page: number;
}

/** The staff view of a module's summary and key terms (`ModuleSummary`). */
export interface ModuleSummary {
  id: string;
  module_id: string;
  version: number;
  status: "draft" | "approved";
  origin: "ai" | "human";
  proposal_id: string | null;
  sentences: SummarySentence[];
  terms: KeyTerm[];
}

/** The medical reviewer's part in a proposal (`MedicalReview`, #244, ADR-0011). */
export interface MedicalReview {
  /** True for an AI-drafted question in a safety-critical course. */
  required: boolean;
  state: "not_required" | "pending" | "approved";
  approved_by: string | null;
  approved_at: string | null;
  question_version: number | null;
}

export interface Proposal {
  id: string;
  kind: "question" | "course_publication" | "module_summary";
  status: "draft" | "approved" | "rejected";
  origin: "human" | "ai";
  proposed_by: string;
  target_id: string;
  course_id: string;
  module_id?: string | null;
  question?: Question;
  summary?: ModuleSummary;
  generation?: GenerationInfo;
  created_at: string;
  decided_by?: string | null;
  decided_at?: string | null;
  decision_note?: string | null;
  /** Absent from a core before #244: read as not required. */
  medical_review?: MedicalReview;
}

/** A content owner has approved; the question waits for the medical reviewer (#244). */
export function awaitsMedicalReviewer(p: Proposal): boolean {
  return p.status === "draft" && p.medical_review?.state === "pending" && !!p.decided_by;
}

/** A proposal of kind `question` always carries its question. */
export type QuestionProposal = Proposal & { question: Question };

export function isQuestionProposal(p: Proposal): p is QuestionProposal {
  return p.kind === "question" && p.question !== undefined;
}

/** The fields a PATCH may change (`QuestionPatch`). The status is not one of them. */
export interface QuestionPatch {
  text: Bilingual;
  explanation: Bilingual;
  options?: { id?: string; text: Bilingual; correct: boolean }[];
  expected_points?: ExpectedPoint[];
  grader?: "ai" | "human";
  /** Null clears the level. */
  level?: QuestionLevel | null;
}

export type QuestionLevel = 1 | 2 | 3;

export const TEXT_MAX = 1000;

/** An instructor's decision on one free-text answer, kept for the AI grader. It names no learner. */
export interface GradeExample {
  id: string;
  question_id: string;
  question_version: number;
  answer_text: string;
  points: { text: string; covered: boolean; weight: number }[];
  score: number;
  verdict: "correct" | "incorrect";
  /** public: from a demo account; restricted: from a real learner (SEC-23). */
  classification: "public" | "restricted";
  graded_by: string;
  grade_id: string;
  created_at: string;
}
