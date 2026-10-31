import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { AnswerResult } from "./types";

function pages(start: number | null, end: number | null): string | null {
  if (start === null) return null;
  return end !== null && end !== start ? `${start}–${end}` : String(start);
}

/**
 * A cited answer made of quoted approved passages, or the refusal that stands in its place
 * (AST-01, AST-02, AST-06, SCN-05). A hosted model is labeled (ADR-0014). A citation that
 * names its page links to the page viewer on the search page.
 */
export default function AnswerView({ result }: { result: AnswerResult }) {
  const { t } = useTranslation();
  return (
    <>
      {result.ai?.showcase && (
        <p className="badge badge-warn" role="note">
          {t("assistant.hosted")}
        </p>
      )}
      {result.status === "answered" && (
        <section className="answer-box" aria-labelledby="assistant-answer-title">
          <h2 id="assistant-answer-title">{t("assistant.answer")}</h2>
          <ol className="citations">
            {result.citations.map((c) => (
              <li key={c.marker} value={c.marker}>
                <div className="source">
                  <blockquote lang="lv">{c.quote}</blockquote>
                  <p className="small muted">
                    {t("assistant.source", { document: c.document_title, version: c.version_number })}
                    {pages(c.page_start, c.page_end) &&
                      `, ${t("assistant.page", { pages: pages(c.page_start, c.page_end) })}`}
                    {c.heading_path.length > 0 && ` · ${c.heading_path.join(" › ")}`}
                  </p>
                  {c.page !== undefined && (
                    <Link className="link-button" to={`/search?v=${c.version_id}&p=${c.page}`}>
                      {t("search.openPage", { page: c.page })}
                    </Link>
                  )}
                </div>
              </li>
            ))}
          </ol>
        </section>
      )}
      {result.status === "refused" && result.refusal && (
        <section className="refusal" role="status" data-reason={result.refusal.reason}>
          <h2>{t("assistant.refusedTitle")}</h2>
          <p>{result.refusal.message}</p>
          {result.refusal.pointer && (
            <Link className="link-button" to={`/lessons/${result.refusal.pointer.lesson_id}`}>
              {t("assistant.toLesson", { lesson: result.refusal.pointer.lesson_id })}
            </Link>
          )}
        </section>
      )}
    </>
  );
}
