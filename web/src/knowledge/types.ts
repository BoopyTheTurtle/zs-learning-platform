import type { Clearance } from "../auth/types";

/** Shapes of contracts/knowledge.openapi.yaml for documents and versions. */
export const CLASSIFICATIONS: Clearance[] = ["public", "internal", "restricted"];

export type VersionStatus =
  | "uploaded"
  | "scanned"
  | "extracted"
  | "in_review"
  | "approved"
  | "superseded"
  | "revoked"
  | "rejected"
  | "deleted";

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
}

export interface Doc {
  id: string;
  title: string;
  classification: Clearance;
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
  page_start: number | null;
  page_end: number | null;
  heading_path: string[];
}

export interface AnswerResult {
  status: "answered" | "refused";
  answer: string | null;
  citations: Citation[];
  refusal: {
    reason: RefusalReason;
    message: string;
    pointer: { lesson_id: string; blocks: string[] } | null;
  } | null;
  /** Where the model ran; show a label when `showcase` is true (ADR-0014). */
  ai: { locality: "local" | "private_cloud" | "public_cloud"; showcase: boolean } | null;
}

/** What a lesson test result hands to "explain this concept" (core Feedback fields). */
export interface LessonContext {
  lesson_id: string;
  blocks: string[];
  source: { doc: string; date: string; section: string };
}
