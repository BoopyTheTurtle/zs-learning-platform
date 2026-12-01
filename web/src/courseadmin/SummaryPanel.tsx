import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import type { Module } from "../courses/types";
import type { Proposal } from "../questions/types";
import { coreDetail, errorKey } from "./logic";
import type { SummaryDraftResult } from "./types";

interface Props {
  module: Module;
  /** Only a content owner approves, edits a draft, or discards it (core: PRN-07). */
  canDecide: boolean;
}

/**
 * The AI summary and key terms of one module (AUT-03, CNT-03). An instructor or content owner asks
 * for a draft (POST /v1/modules/{id}/summary-drafts); the draft shows each sentence and term with its
 * quote and page, and a content owner approves, edits, or discards it. Nothing here publishes: a
 * learner sees the text only once core has approved it.
 */
export default function SummaryPanel({ module, canDecide }: Props) {
  const { t } = useTranslation();
  const { get, post, patch } = useAuth();
  const [draft, setDraft] = useState<Proposal | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<SummaryDraftResult | null>(null);
  const [failure, setFailure] = useState<unknown>(null);
  const [edits, setEdits] = useState<string[] | null>(null);
  const [approved, setApproved] = useState(false);

  const load = useCallback(() => {
    get<Proposal[]>(`/v1/proposals?kind=module_summary&status=draft&module_id=${module.id}`)
      .then((list) => setDraft(list[0] ?? null))
      .catch(() => undefined); // no draft shown; the button still works
  }, [get, module.id]);
  useEffect(load, [load]);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setFailure(null);
    try {
      await action();
    } catch (error) {
      setFailure(error);
    } finally {
      setBusy(false);
    }
  }

  const ask = () =>
    run(async () => {
      setApproved(false);
      const made = await post<SummaryDraftResult>(`/v1/modules/${module.id}/summary-drafts`);
      setResult(made);
      setEdits(null);
      load();
    });

  const decide = (verb: "approve" | "reject") =>
    run(async () => {
      if (!draft) return;
      await post(`/v1/proposals/${draft.id}/${verb}`, {});
      setApproved(verb === "approve");
      setDraft(null);
      setEdits(null);
    });

  const save = () =>
    run(async () => {
      const summary = draft?.summary;
      if (!summary || !edits) return;
      const sentences = summary.sentences.map((s, i) => (s.text ? { ...s, text: { ...s.text, lv: edits[i] } } : s));
      await patch(`/v1/module-summaries/${summary.id}`, { sentences });
      setEdits(null);
      load();
    });

  const summary = draft?.summary;
  return (
    <div className="ca-summary">
      <h4>{t("courseAdmin.summary.title")}</h4>
      <p className="muted small">{t("courseAdmin.summary.help")}</p>
      <div className="ca-actions">
        <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => void ask()}>
          {busy ? t("courseAdmin.summary.drafting") : t("courseAdmin.summary.ask")}
        </button>
      </div>
      {result && result.proposal === null && (
        <p className="notice" role="status">
          {t("courseAdmin.summary.none", { count: result.rejected.length })}
        </p>
      )}
      {result && result.rejected.length > 0 && (
        <details>
          <summary>{t("courseAdmin.summary.rejected", { count: result.rejected.length })}</summary>
          <ul>
            {result.rejected.map((r, i) => (
              <li key={i}>
                <span className="badge badge-warn">{t(`courseAdmin.summary.reason.${r.code}`)}</span>{" "}
                {r.page !== null && <span className="faint small">{t("courseAdmin.summary.page", { page: r.page })} </span>}
                {r.text}
              </li>
            ))}
          </ul>
        </details>
      )}
      {approved && (
        <p className="notice" role="status">
          {t("courseAdmin.summary.approved")}
        </p>
      )}
      {summary && (
        <div className="panel-quiet" aria-label={t("courseAdmin.summary.draftLabel")}>
          <span className="badge badge-warn">{t("courseAdmin.summary.draftBadge")}</span>
          <ol>
            {summary.sentences.map((s, i) => (
              <li key={i}>
                {edits && s.text ? (
                  <textarea
                    aria-label={t("courseAdmin.summary.sentence", { n: i + 1 })}
                    value={edits[i]}
                    maxLength={400}
                    onChange={(e) => setEdits(edits.map((v, j) => (j === i ? e.target.value : v)))}
                  />
                ) : (
                  s.text && <p>{s.text.lv}</p>
                )}
                <blockquote className="small">
                  {s.quote} <span className="faint">({t("courseAdmin.summary.page", { page: s.page })})</span>
                </blockquote>
              </li>
            ))}
          </ol>
          {summary.terms.length > 0 && (
            <ul>
              {summary.terms.map((term, i) => (
                <li key={i}>
                  <strong>{term.term.lv}</strong>
                  {term.definition && <>: {term.definition.lv}</>}{" "}
                  <span className="faint small">
                    “{term.quote}” ({t("courseAdmin.summary.page", { page: term.page })})
                  </span>
                </li>
              ))}
            </ul>
          )}
          {canDecide && (
            <div className="ca-actions">
              <button type="button" className="btn btn-primary btn-sm" disabled={busy || edits !== null} onClick={() => void decide("approve")}>
                {t("courseAdmin.summary.approve")}
              </button>
              {edits === null ? (
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={busy || summary.sentences.every((s) => !s.text)}
                  onClick={() => setEdits(summary.sentences.map((s) => s.text?.lv ?? ""))}
                >
                  {t("courseAdmin.summary.edit")}
                </button>
              ) : (
                <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => void save()}>
                  {t("courseAdmin.summary.save")}
                </button>
              )}
              <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => void decide("reject")}>
                {t("courseAdmin.summary.discard")}
              </button>
            </div>
          )}
        </div>
      )}
      {failure !== null && (
        <p role="alert" className="error">
          {t(`courseAdmin.error.${errorKey(failure)}`)}
          {coreDetail(failure) && <span className="faint small"> ({coreDetail(failure)})</span>}
        </p>
      )}
    </div>
  );
}
