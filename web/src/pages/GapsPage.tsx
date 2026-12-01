import { useTranslation } from "react-i18next";
import { useKnowledgeGet } from "../knowledge/useKnowledgeGet";
import type { EmptySearches, RefusalGaps } from "../knowledge/types";
import "../questionstats.css";

/**
 * The gaps in the material (ANA-03, SEC-23): the questions the assistant refused, grouped by topic
 * and reason, and the searches that found nothing. Counts only: the service sends no user and no
 * question text. A content owner or an administrator reads it.
 */
export default function GapsPage() {
  const { t } = useTranslation();
  const refusals = useKnowledgeGet<RefusalGaps>("/v1/gaps/refusals");
  const empty = useKnowledgeGet<EmptySearches>("/v1/gaps/empty-searches");

  return (
    <>
      <h1>{t("gaps.title")}</h1>
      <p className="muted">{t("gaps.intro")}</p>

      <section className="panel" aria-labelledby="gaps-refusals">
        <h2 id="gaps-refusals">{t("gaps.refusals")}</h2>
        {refusals.state === "loading" && <p className="muted">{t("gaps.loading")}</p>}
        {refusals.state === "error" && <p role="alert">{t("gaps.failed")}</p>}
        {refusals.state === "ready" && (
          <>
            <p className="small muted">
              {t("gaps.totals", { refusals: refusals.data.total_refusals, answers: refusals.data.total_answers })}
            </p>
            {refusals.data.topics.length === 0 ? (
              <p className="muted">{t("gaps.noRefusals")}</p>
            ) : (
              <table className="qs-table">
                <thead>
                  <tr>
                    <th>{t("gaps.topic")}</th>
                    <th className="num">{t("gaps.count")}</th>
                    <th>{t("gaps.reasonHeading")}</th>
                    <th className="num">{t("gaps.notHelpful")}</th>
                  </tr>
                </thead>
                <tbody>
                  {refusals.data.topics.map((topic) => (
                    <tr key={topic.topic}>
                      <td>{topic.stems.join(" ")}</td>
                      <td className="num">{topic.refusals}</td>
                      <td>
                        {topic.by_reason.map((r) => `${t(`gaps.reason.${r.reason}`)}: ${r.count}`).join(", ")}
                      </td>
                      <td className="num">{topic.not_helpful}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </>
        )}
      </section>

      <section className="panel" aria-labelledby="gaps-empty">
        <h2 id="gaps-empty">{t("gaps.emptySearches")}</h2>
        {empty.state === "loading" && <p className="muted">{t("gaps.loading")}</p>}
        {empty.state === "error" && <p role="alert">{t("gaps.failed")}</p>}
        {empty.state === "ready" && (
          <>
            <p className="small muted">
              {t("gaps.searchTotals", { empty: empty.data.total_empty, searches: empty.data.total_searches })}
            </p>
            {empty.data.terms.length === 0 ? (
              <p className="muted">{t("gaps.noEmpty")}</p>
            ) : (
              <table className="qs-table">
                <thead>
                  <tr>
                    <th>{t("gaps.terms")}</th>
                    <th className="num">{t("gaps.searches")}</th>
                  </tr>
                </thead>
                <tbody>
                  {empty.data.terms.map((row) => (
                    <tr key={row.terms.join(" ")}>
                      <td>{row.terms.join(" ")}</td>
                      <td className="num">{row.searches}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </>
        )}
      </section>
    </>
  );
}
