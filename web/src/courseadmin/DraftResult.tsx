import { useTranslation } from "react-i18next";
import type { QuestionDraftResult } from "./types";

/** "1–3, 5" for page ranges; a single page stands alone. */
function ranges(list: { first: number; last: number }[]): string {
  return list.map((r) => (r.first === r.last ? String(r.first) : `${r.first}–${r.last}`)).join(", ");
}

/**
 * What a drafting run did (AUT-04, CNT-03): the drafts saved, the pages the AI read and any it
 * did not, and each rejected draft with the page it cited and its reason.
 */
export default function DraftResult({ result }: { result: QuestionDraftResult }) {
  const { t } = useTranslation();
  const rejected = result.rejected.reduce((sum, r) => sum + r.count, 0);
  const drafts = result.rejected_drafts ?? [];
  const sent = result.pages_sent ?? [];
  const notSent = result.pages_not_sent ?? [];
  return (
    <div className="notice" role="status">
      <p>
        {t("courseAdmin.modules.saved", { count: result.proposals.length })}{" "}
        {rejected > 0 ? t("courseAdmin.modules.rejected", { count: rejected }) + ":" : t("courseAdmin.modules.rejectedNone")}
      </p>
      {rejected > 0 && (
        <ul className="ca-reasons">
          {result.rejected.map((r) => (
            <li key={r.code}>
              {r.count} × {t(`courseAdmin.modules.reason.${r.code}`)}
            </li>
          ))}
        </ul>
      )}
      {drafts.length > 0 && (
        <details className="ca-rejected-drafts">
          <summary>{t("courseAdmin.modules.result.rejectedDrafts", { count: drafts.length })}</summary>
          <ul>
            {drafts.map((d, i) => (
              <li key={i}>
                <span className="badge badge-warn">{t(`courseAdmin.modules.reason.${d.code}`)}</span>{" "}
                {d.page !== null && <span className="faint small">{t("courseAdmin.modules.result.page", { page: d.page })}: </span>}
                {d.text ?? t("courseAdmin.modules.result.noText")}
              </li>
            ))}
          </ul>
        </details>
      )}
      {sent.length > 0 && <p className="small">{t("courseAdmin.modules.result.pagesSent", { pages: ranges(sent) })}</p>}
      {notSent.length > 0 && <p className="small">{t("courseAdmin.modules.result.pagesNotSent", { pages: notSent.join(", ") })}</p>}
      <p className="faint small">{t("courseAdmin.modules.model", { model: result.generation.model, provider: result.generation.provider })}</p>
    </div>
  );
}
