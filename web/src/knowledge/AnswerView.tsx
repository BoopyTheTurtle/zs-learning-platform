import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import RateAnswer from "./RateAnswer";
import type { AnswerResult } from "./types";

function pages(start: number | null, end: number | null): string | null {
  if (start === null) return null;
  return end !== null && end !== start ? `${start}–${end}` : String(start);
}

/**
 * A cited answer made of quoted approved passages, or the refusal that stands in its place
 * (AST-01, AST-02, AST-06, SCN-05). A hosted model is labeled (ADR-0014). A citation that
 * names its page links to the page viewer on the search page.
 *
 * In explanation mode (documents that are not safety-critical, AST-03, ADR-0011) the model's
 * sentences stand above the quotes under a visible AI-written label, and each sentence links to
 * the quotes it rests on. The sentences show only when the service says the mode is `explanation`.
 */
export default function AnswerView({ result }: { result: AnswerResult }) {
  const { t } = useTranslation();
  const sentences = result.mode === "explanation" ? (result.explanation ?? []) : [];
  const explained = sentences.length > 0;
  return (
    <>
      {result.ai?.showcase && (
        <p className="badge badge-warn" role="note">
          {t("assistant.hosted")}
        </p>
      )}
      {result.status === "answered" && (
        <section className="answer-box" aria-labelledby="assistant-answer-title">
          {explained && (
            <div className="explanation" role="group" aria-labelledby="assistant-explanation-title">
              <div className="row-between wrap">
                <h2 id="assistant-explanation-title">{t("assistant.explanation")}</h2>
                <span className="badge badge-warn" role="note">
                  {t("assistant.aiWritten")}
                </span>
              </div>
              <ol className="explanation-sentences">
                {sentences.map((s, i) => (
                  <li key={i}>
                    {s.text}{" "}
                    {s.markers.map((marker) => (
                      <a key={marker} className="marker-link" href={`#answer-source-${marker}`} aria-label={t("assistant.toSource", { marker })}>
                        [{marker}]
                      </a>
                    ))}
                  </li>
                ))}
              </ol>
              <p className="small muted">{t("assistant.aiWrittenHint")}</p>
            </div>
          )}
          <h2 id="assistant-answer-title">{explained ? t("assistant.sources") : t("assistant.answer")}</h2>
          <ol className="citations">
            {result.citations.map((c) => (
              <li key={c.marker} value={c.marker} id={`answer-source-${c.marker}`}>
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
        </section>
      )}
      {result.answer_id && <RateAnswer key={result.answer_id} answerId={result.answer_id} />}
    </>
  );
}
