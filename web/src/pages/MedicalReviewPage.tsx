import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import QuestionDetail from "../questions/QuestionDetail";
import type { Actions, MedicalActions } from "../questions/QuestionDetail";
import { isQuestionProposal } from "../questions/types";
import type { Proposal, QuestionProposal } from "../questions/types";
import "../questions.css";

function excerpt(text: string): string {
  return text.length > 110 ? `${text.slice(0, 107)}…` : text;
}

// The reviewer never edits or discards; QuestionDetail shows no button that would call these.
const NO_OWNER_ACTIONS: Actions = {
  approve: async () => undefined,
  save: async () => undefined,
  discard: async () => undefined,
};

/**
 * The medical reviewer's queue (ADR-0011, CNT-03, PRN-07, #244). It lists the AI-drafted questions
 * of safety-critical courses that wait for a medical approval, each beside its source page. The
 * reviewer approves or rejects; core records the approval, writes the audit event, and publishes
 * the question only when a content owner has approved the same version too. Core answers this role
 * with these questions only, so the page asks for nothing else.
 */
export default function MedicalReviewPage() {
  const { t } = useTranslation();
  const { get, post } = useAuth();
  const [proposals, setProposals] = useState<QuestionProposal[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  useEffect(() => {
    let live = true;
    get<Proposal[]>("/v1/proposals?kind=question&medical_review=pending")
      .then((list) => live && setProposals(list.filter(isQuestionProposal)))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [get]);

  const list = useMemo(
    () => [...(proposals ?? [])].sort((a, b) => a.created_at.localeCompare(b.created_at)),
    [proposals],
  );
  const shownId = list.some((p) => p.id === selectedId) ? selectedId : (list[0]?.id ?? null);
  const selected = list.find((p) => p.id === shownId) ?? null;

  const medical: MedicalActions = useMemo(() => {
    // A decided question drops out; the oldest one left is on show next.
    const remove = (id: string) => setProposals((current) => current && current.filter((p) => p.id !== id));
    return {
      approve: async (proposal) => {
        await post<Proposal>(`/v1/proposals/${proposal.id}/medical-approval`, {});
        setDone(true);
        remove(proposal.id);
      },
      reject: async (proposal) => {
        await post<Proposal>(`/v1/proposals/${proposal.id}/reject`, {});
        setDone(false);
        remove(proposal.id);
      },
    };
  }, [post]);

  return (
    <>
      <h1>{t("medical.title")}</h1>
      <p className="muted">{t("medical.intro")}</p>
      {done && (
        <p className="notice" role="status">
          {t("medical.done")}
        </p>
      )}
      {failed && (
        <p role="alert" className="error">
          {t("errors.generic")}
        </p>
      )}
      {!failed && proposals === null && <p className="muted">{t("common.loading")}</p>}
      {proposals && list.length === 0 && <p className="panel-quiet">{t("medical.empty")}</p>}
      {list.length > 0 && (
        <div className="qq-layout">
          <aside className="qq-list" aria-label={t("medical.listLabel")}>
            <ul className="qq-items">
              {list.map((proposal) => (
                <li key={proposal.id} className={proposal.id === shownId ? "selected" : undefined}>
                  <button
                    type="button"
                    className="qq-item"
                    aria-current={proposal.id === shownId ? "true" : undefined}
                    onClick={() => setSelectedId(proposal.id)}
                  >
                    <span className="qq-item-text">{excerpt(proposal.question.text.lv)}</span>
                    <span className="qq-item-meta">
                      <span className="faint small">
                        {t(`questions.type.${proposal.question.type}`)} ·{" "}
                        {t("questions.version", { n: proposal.question.version })}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </aside>
          {selected && (
            <QuestionDetail key={selected.id} proposal={selected} actions={NO_OWNER_ACTIONS} medical={medical} examples={false} />
          )}
        </div>
      )}
    </>
  );
}
