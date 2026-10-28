import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import type { ChunkPage, ReviewChunk } from "./review";

const PAGE_SIZE = 50;

function pages(chunk: ReviewChunk): string | null {
  if (chunk.page_start === null) return null;
  return chunk.page_end && chunk.page_end !== chunk.page_start
    ? `${chunk.page_start}–${chunk.page_end}`
    : String(chunk.page_start);
}

/**
 * The extracted text of one version, in order, with the page and heading of each chunk: what the
 * reviewer approves is what they read here. Fifty chunks load at a time.
 */
export default function ChunkList({ versionId }: { versionId: string }) {
  const { t } = useTranslation();
  const { knowledge } = useAuth();
  const [chunks, setChunks] = useState<ReviewChunk[]>([]);
  const [total, setTotal] = useState(0);
  const [next, setNext] = useState<number | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");

  const load = useCallback(
    (after: number | null) => {
      setState("loading");
      const query = after === null ? "" : `&after=${after}`;
      knowledge<ChunkPage>(`/v1/versions/${versionId}/chunks?limit=${PAGE_SIZE}${query}`)
        .then((page) => {
          setChunks((current) => (after === null ? page.items : [...current, ...page.items]));
          setTotal(page.total);
          setNext(page.next_after);
          setState("ready");
        })
        .catch(() => setState("error"));
    },
    [knowledge, versionId],
  );

  useEffect(() => load(null), [load]);

  return (
    <section aria-labelledby="chunks-heading">
      <h2 id="chunks-heading">{t("review.chunksHeading")}</h2>
      {state === "ready" && <p className="muted">{t("review.chunksShown", { shown: chunks.length, total })}</p>}
      <ol className="review-chunks">
        {chunks.map((chunk) => (
          <li key={chunk.id}>
            <p className="muted review-chunk-meta">
              <span>{t("review.chunkNumber", { n: chunk.ordinal + 1 })}</span>
              {pages(chunk) && <span> · {t("review.pages", { pages: pages(chunk) })}</span>}
              {chunk.heading_path.length > 0 && <span> · {chunk.heading_path.join(" › ")}</span>}
            </p>
            <p className="review-chunk-text">{chunk.text}</p>
          </li>
        ))}
      </ol>
      {state === "loading" && <p className="muted">{t("common.loading")}</p>}
      {state === "error" && (
        <p role="alert" className="error">
          {t("review.chunksError")}{" "}
          <button type="button" onClick={() => load(chunks.length ? chunks[chunks.length - 1].ordinal : null)}>
            {t("review.retry")}
          </button>
        </p>
      )}
      {state === "ready" && next !== null && (
        <button type="button" onClick={() => load(next)}>
          {t("review.loadMore")}
        </button>
      )}
    </section>
  );
}
