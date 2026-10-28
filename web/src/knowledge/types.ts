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
  | "deleted";

export interface DocVersion {
  id: string;
  document_id: string;
  version_number: number;
  status: VersionStatus;
  filename: string;
  format: "pdf" | "docx" | "txt" | "html";
  size_bytes: number;
  sha256: string;
  language: string;
  page_count: number | null;
  chunk_count: number;
  scanner: string;
  created_at: string;
  created_by: string;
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

/** Same default as the service (KNOWLEDGE_MAX_UPLOAD_BYTES); the service has the last word. */
export const MAX_UPLOAD_BYTES = 25 * 1024 * 1024;
export const ACCEPTED_EXTENSIONS = ".pdf,.docx,.txt,.html,.htm";
