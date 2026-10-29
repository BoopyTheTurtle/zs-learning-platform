import type { Passage } from "./types";

/**
 * Fill what a search result may lack. The contract promises `page`, `snippet`, and `page_image_url`;
 * if a service drifts from it, the page should still show the passage text instead of a blank screen.
 */
export function withDefaults(raw: Partial<Passage> & Pick<Passage, "chunk_id" | "version_id">): Passage {
  const page = raw.page ?? raw.page_start ?? 1;
  return {
    document_id: "",
    document_title: "",
    version_number: 1,
    classification: "public",
    page_start: null,
    page_end: null,
    text: "",
    score: 0,
    dense_similarity: null,
    keyword_match: false,
    ...raw,
    page,
    snippet: raw.snippet ?? raw.text ?? "",
    page_image_url: raw.page_image_url ?? `/v1/versions/${raw.version_id}/pages/${page}/image`,
    heading_path: raw.heading_path ?? [],
  };
}
