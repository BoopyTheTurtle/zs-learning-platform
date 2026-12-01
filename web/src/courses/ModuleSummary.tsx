import { useTranslation } from "react-i18next";
import { useCoreGet } from "../auth/useCoreGet";
import type { ModuleSummaryView } from "./types";

/**
 * The approved summary and key terms of a module (AUT-03, CNT-03). Core answers 404 until a content
 * owner has approved one, and the section then stays out of the page. A sentence without text is a
 * quote from the slides, shown as a quote (ADR-0011).
 */
export default function ModuleSummary({ moduleId, lang }: { moduleId: string; lang: "lv" | "en" }) {
  const { t } = useTranslation();
  const loaded = useCoreGet<ModuleSummaryView>(`/v1/modules/${encodeURIComponent(moduleId)}/summary?lang=${lang}`);
  if (loaded.state !== "ready") return null;
  const { sentences, terms } = loaded.data;
  return (
    <section className="module-test panel module-summary" aria-labelledby="module-summary-title">
      <h2 id="module-summary-title" className="section-title">{t("courses.summary.title")}</h2>
      <ul className="summary-sentences">
        {sentences.map((s, i) => (
          <li key={i}>
            {s.text !== null ? (
              <>
                <span>{s.text}</span>{" "}
                <span className="faint tiny">{t("courses.summary.slide", { page: s.source.page })}</span>
              </>
            ) : (
              <blockquote>
                {s.quote}
                <footer className="faint tiny">{t("courses.summary.slide", { page: s.source.page })}</footer>
              </blockquote>
            )}
          </li>
        ))}
      </ul>
      {terms.length > 0 && (
        <>
          <h3 className="section-title">{t("courses.summary.terms")}</h3>
          <dl className="summary-terms">
            {terms.map((term, i) => (
              <div key={i}>
                <dt>{term.term}</dt>
                <dd>
                  {term.definition ?? <q>{term.quote}</q>}{" "}
                  <span className="faint tiny">{t("courses.summary.slide", { page: term.source.page })}</span>
                </dd>
              </div>
            ))}
          </dl>
        </>
      )}
    </section>
  );
}
