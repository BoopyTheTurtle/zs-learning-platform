/**
 * Types for the clickable TCCC/CLS demo. Shapes follow contracts/*.openapi.yaml where a
 * contract exists (ContentSource, proposals, /v1/answer); the rest are marked as proposed.
 */

export type Phase = "CUF" | "TFC" | "TACEVAC";
export type MarchLetter = "M" | "A" | "R" | "C" | "H" | "P" | "A2" | "W" | "S";

/** Content status as content/README.md defines it. Nothing is approved yet. */
export type ContentStatus = "draft" | "approved";

/** Where a fact comes from: an official LV TCCC module and slide (CNT-03). */
export interface SlideRef {
  module: number;
  slide: number;
}

export interface Module {
  number: number;
  /** Title as the official module file names it. */
  title: string;
  short: string;
  /** false for module 5: the customer has not supplied it. */
  available: boolean;
  slides: number;
  status: ContentStatus;
}

export interface Topic {
  id: string;
  title: string;
  phase: Phase | "visi";
  march?: MarchLetter;
  refs: SlideRef[];
}

export interface Option {
  id: string;
  text: string;
}

/** One decision in a scenario: one screen, one choice. */
export interface Decision {
  id: string;
  phase: Phase;
  march?: MarchLetter;
  topic: string;
  /** Situation text: the narrative part, which the AI may write (ADR-0011). */
  situation: string;
  question: string;
  options: Option[];
  /** Answer key taken from the source slide; still a draft until an instructor approves it. */
  sourceKey: string;
  /** Question-bank item in content/ that this decision mirrors, if any. */
  bankId?: string;
  /** Short verbatim line from the source slide. */
  quote: string;
  ref: SlideRef;
  /** Approved explanation; null until an instructor approves one. */
  approvedExplanation: string | null;
  status: ContentStatus;
}

export interface Scenario {
  id: string;
  title: string;
  minutes: number;
  intro: string;
  decisions: Decision[];
}

export interface BaselineQuestion {
  id: string;
  topic: string;
  question: string;
  options: Option[];
  sourceKey: string;
  ref: SlideRef;
}

export interface Attempt {
  decisionId: string;
  topic: string;
  chosen: string;
  correct: boolean;
  at: string;
  kind: "scenario" | "check";
}

export interface Profile {
  nickname: string;
  unit: string;
  role: string;
  lastCls: string;
  baseline: { correct: number; total: number } | null;
}

export type ProposalStatus = "draft" | "changes_requested" | "approved" | "rejected" | "published";

/** An AI draft or a learner question waiting for a human (core /v1/proposals). */
export interface Proposal {
  id: string;
  kind: "scenario_story" | "learner_question";
  title: string;
  topic: string;
  createdAt: string;
  createdBy: string;
  status: ProposalStatus;
  version: number;
  draft: string;
  /** Decisions come from the question bank; the AI writes only the story. */
  decisionIds: string[];
  refs: SlideRef[];
  checks: { label: string; ok: boolean }[];
  history: { version: number; at: string; by: string; note: string }[];
}

export interface AuditEvent {
  id: string;
  at: string;
  actor: string;
  action: string;
  target: string;
}

/** knowledge POST /v1/answer: a grounded answer with citations, or a refusal. */
export interface Answer {
  refused: boolean;
  reason?: "no_source" | "medic_level";
  text: string;
  quotes: { text: string; ref: SlideRef }[];
}
