import type { Clearance } from "../auth/types";
import type { DocVersion } from "./types";

/** Shapes of the review endpoints in contracts/knowledge.openapi.yaml. */
export const REJECT_REASONS = [
  "content_wrong",
  "extraction_poor",
  "outdated",
  "duplicate",
  "out_of_scope",
  "other",
] as const;
export type RejectReason = (typeof REJECT_REASONS)[number];

export interface VersionDetail extends DocVersion {
  document_title: string;
  classification: Clearance;
  scan: { scanner: string; verdict: "clean"; scanned_at: string | null };
  extraction: {
    extracted_at: string | null;
    language: string;
    page_count: number | null;
    chunk_count: number;
    token_estimate: number;
    /** PDF pages outside every chunk's page range; null for formats without pages. */
    pages_uncovered: number[] | null;
  };
}

export interface ReviewChunk {
  id: string;
  ordinal: number;
  page_start: number | null;
  page_end: number | null;
  heading_path: string[];
  text: string;
  token_estimate: number;
}

export interface ChunkPage {
  items: ReviewChunk[];
  total: number;
  next_after: number | null;
}
