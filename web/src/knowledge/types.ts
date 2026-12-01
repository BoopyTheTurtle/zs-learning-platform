import type { Clearance } from "../auth/types";

/** Shapes of contracts/knowledge.openapi.yaml for documents and versions. */
export const CLASSIFICATIONS: Clearance[] = ["public", "internal", "restricted"];

export type VersionStatus =
  | "uploaded"
  | "scanned"
  | "processed"
  | "extracted"
  | "in_review"
  | "approved"
  | "published"
  | "superseded"
  | "revoked"
  | "withdrawn"
  | "rejected"
  | "deleted";

/** What a version's ingestion counted (DOC-10). Null or absent for a version stored before #268. */
export interface Coverage {
  sections: number;
  chars_extracted: number;
  chars_indexed: number;
  empty_pages: number[];
  warnings: ("shortfall" | "empty_pages")[];
}

/** The four stages of a version's background ingestion, in order (#254, DOC-01). */
export const INGESTION_STAGES = ["scan", "extract", "render", "index"] as const;
export type IngestionStageName = (typeof INGESTION_STAGES)[number];

export interface IngestionStage {
  stage: IngestionStageName;
  status: "pending" | "running" | "done" | "failed";
  started_at: string | null;
  finished_at: string | null;
  /** Set when the stage failed. `message` is for people, in English; `code` picks the local text. */
  error: { code: string; message: string } | null;
}

/** queued: waits for the worker; running: a stage runs; done: published; failed: a stage failed; stopped: withdrawn first. */
export interface Ingestion {
  state: "queued" | "running" | "done" | "failed" | "stopped";
  stages: IngestionStage[];
  /** True when a retry can cure the failure. */
  retryable: boolean;
}

export interface DocVersion {
  id: string;
  document_id: string;
  version_number: number;
  status: VersionStatus;
  filename: string;
  format: "pdf" | "docx" | "pptx" | "txt" | "html";
  size_bytes: number;
  sha256: string;
  language: string;
  page_count: number | null;
  chunk_count: number;
  scanner: string;
  created_at: string;
  created_by: string;
  approved_at: string | null;
  approved_by: string | null;
  revoked_at: string | null;
  revoked_by: string | null;
  rejected_at: string | null;
  rejected_by: string | null;
  reject_reason: string | null;
  coverage?: Coverage | null;
  /** Null or absent for a version stored before background ingestion (#254). */
  ingestion?: Ingestion | null;
}

/** Whether the version still waits for its stages, so a page polls it. */
export function isProcessing(version: DocVersion): boolean {
  return version.ingestion?.state === "queued" || version.ingestion?.state === "running";
}

export interface Doc {
  id: string;
  title: string;
  classification: Clearance;
  /** Answers from the document are quotes only while this holds (ADR-0011). A service from before #222 sends none: read that as true. */
  safety_critical?: boolean;
  /** The group IDs the document is for (DOC-06); empty means everyone with the clearance. A service from before #252 sends none. */
  audience?: string[];
  language: string;
  created_at: string;
  created_by: string;
  version_count: number;
  latest_version: DocVersion;
}

export interface UploadResult {
  document: Doc;
  version: DocVersion;
}

/** Same defaults as the service (KNOWLEDGE_MAX_UPLOAD_BYTES, KNOWLEDGE_MAX_UPLOAD_BYTES_OFFICE);
 * the service has the last word. DOCX and PPTX get the higher limit: they carry images. */
export const MAX_UPLOAD_BYTES = 25 * 1024 * 1024;
export const MAX_OFFICE_UPLOAD_BYTES = 100 * 1024 * 1024;
export const ACCEPTED_EXTENSIONS = ".pdf,.docx,.pptx,.txt,.html,.htm";

export function uploadLimit(filename: string): number {
  return /\.(docx|pptx)$/i.test(filename) ? MAX_OFFICE_UPLOAD_BYTES : MAX_UPLOAD_BYTES;
}

/** Shapes of POST /v1/answer in contracts/knowledge.openapi.yaml. */
export type RefusalReason =
  | "medic_level"
  | "off_topic"
  | "no_source"
  | "invalid_answer"
  | "answer_incomplete"
  | "ai_unavailable";

export interface Citation {
  marker: number;
  quote: string;
  chunk_id: string;
  document_id: string;
  document_title: string;
  version_id: string;
  version_number: number;
  /** The page or slide the quote starts on, with the path of its image (AST-07). The service
   * sends both since #220; a citation from an older service has neither and gets no page link. */
  page?: number;
  page_image_url?: string;
  page_start: number | null;
  page_end: number | null;
  heading_path: string[];
}

/** One model-written sentence and the markers of the citations it rests on (AST-03). */
export interface ExplanationSentence {
  text: string;
  markers: number[];
}

/** The document, and the slide, a question is about; narrows retrieval, never widens access. */
export interface AnswerScope {
  document_id: string;
  page?: number;
}

export interface AnswerResult {
  /** Random, the asker's own: it lets them rate the answer once (#247). Null or absent: no rating. */
  answer_id?: string | null;
  status: "answered" | "refused";
  /** What the model was allowed to write; absent (a service from before #222) means quotes. */
  mode?: "quotes" | "explanation";
  answer: string | null;
  /** Sentences in explanation mode; empty otherwise. Model-written: the view labels them. */
  explanation?: ExplanationSentence[];
  citations: Citation[];
  refusal: {
    reason: RefusalReason;
    message: string;
    /** The contract sets it only for a request with a lesson context; the web sends none and does not read it. */
    pointer: { lesson_id: string; blocks: string[] } | null;
  } | null;
  /** Where the model ran; show a label when `showcase` is true (ADR-0014). */
  ai: { locality: "local" | "private_cloud" | "public_cloud"; showcase: boolean } | null;
}

/** Shapes of POST /v1/search in contracts/knowledge.openapi.yaml. */
export interface Passage {
  chunk_id: string;
  document_id: string;
  document_title: string;
  version_id: string;
  version_number: number;
  classification: Clearance;
  /** The page or slide to show for this result. */
  page: number;
  page_start: number | null;
  page_end: number | null;
  /** Plain text of at most 400 characters; the web marks the query terms itself. */
  snippet: string;
  page_image_url: string;
  heading_path: string[];
  text: string;
  score: number;
  dense_similarity: number | null;
  keyword_match: boolean;
}

export interface SearchResponse {
  query: string;
  /** keyword when the query could not be embedded */
  mode: "hybrid" | "keyword";
  results: Passage[];
}

/** Shapes of GET /v1/versions/{id}/pages: what the page viewer steps through. */
export interface PageList {
  version_id: string;
  document_id: string;
  document_title: string;
  page_count: number;
  pdf_url: string;
  pages: { page: number; image_url: string }[];
}

/** Shapes of GET /v1/gaps/refusals and /v1/gaps/empty-searches: counts only (ANA-03). */
export interface RefusalTopic {
  topic: string;
  stems: string[];
  refusals: number;
  by_reason: { reason: RefusalReason; count: number }[];
  not_helpful: number;
  documents: { document_id: string; page: number | null; count: number }[];
}

export interface RefusalGaps {
  since: string;
  until: string;
  total_answers: number;
  total_refusals: number;
  topics: RefusalTopic[];
}

export interface EmptySearches {
  since: string;
  until: string;
  total_searches: number;
  total_empty: number;
  terms: { terms: string[]; searches: number }[];
}
