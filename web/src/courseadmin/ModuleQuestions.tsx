import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import type { Module } from "../courses/types";
import QuestionDetail from "../questions/QuestionDetail";
import type { Actions } from "../questions/QuestionDetail";
import type { Question, QuestionProposal } from "../questions/types";
import "../questions.css";

function excerpt(text: string): string {
  return text.length > 120 ? `${text.slice(0, 117)}…` : text;
}

/** The question in the shape the shared detail takes; only its question and ids are read. */
function asProposal(question: Question, module: Module): QuestionProposal {
  return {
    id: question.proposal_id ?? question.id,
    kind: "question",
    status: "draft",
    origin: question.origin,
    proposed_by: question.created_by,
    target_id: question.id,
    course_id: module.course_id,
    module_id: module.id,
    question,
    created_at: question.created_at,
  };
}

interface Props {
  module: Module;
  questions: Question[];
  /** Instructors and content owners open, edit, and discard; core lets both (CNT-01). */
  canAuthor: boolean;
  /** Reload the module's questions after a change, so the list and the counts follow. */
  onChanged: (moduleId: string) => void;
  /** Ask the AI for one more like this question, harder, or easier (AUT-02). */
  onSeed?: (question: Question, direction: "similar" | "harder" | "easier") => void;
  /** A drafting run is going. */
  seedBusy?: boolean;
}

/**
 * The questions of one module on the course page (CNT-03): status and origin of each, and for an
 * author the shared question detail with the source slide beside it. An author edits
 * (PATCH /v1/questions/{id}) and discards a draft (DELETE /v1/questions/{id}); nothing here
 * approves. An edit of an approved question returns it to the drafts, and the detail says so.
 */
export default function ModuleQuestions({ module, questions, canAuthor, onChanged, onSeed, seedBusy = false }: Props) {
  const { t } = useTranslation();
  const { patch, del, hasRole } = useAuth();
  const [openId, setOpenId] = useState<string | null>(null);
  const [discarded, setDiscarded] = useState(false);
  const open = questions.find((q) => q.id === openId) ?? null;

  const actions: Actions = useMemo(
    () => ({
      // The detail shows no approve button here; approval is the content owner's, in the queue.
      approve: async () => undefined,
      save: async (proposal, body) => {
        await patch<Question>(`/v1/questions/${proposal.question.id}`, body);
        onChanged(module.id);
      },
      discard: async (proposal) => {
        await del(`/v1/questions/${proposal.question.id}`);
        setOpenId(null);
        setDiscarded(true);
        onChanged(module.id);
      },
    }),
    [patch, del, onChanged, module.id],
  );

  return (
    <details className="ca-questions">
      <summary>
        {t("courseAdmin.modules.questions")} ({questions.length})
      </summary>
      {questions.length === 0 ? (
        <p className="muted small">{t("courseAdmin.modules.noQuestions")}</p>
      ) : (
        <ul className="ca-qlist">
          {questions.map((q) => (
            <li key={q.id} className={q.id === openId ? "selected" : undefined}>
              <span>{excerpt(q.text.lv)}</span>
              <span className="ca-meta">
                <span className={q.status === "approved" ? "badge badge-ok" : "badge"}>{t(`courseAdmin.modules.qStatus.${q.status}`)}</span>
                <span className={q.origin === "ai" ? "badge badge-warn" : "badge"}>{t(`courseAdmin.modules.origin.${q.origin}`)}</span>
                {canAuthor && (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    aria-expanded={q.id === openId}
                    onClick={() => {
                      setDiscarded(false);
                      setOpenId(q.id === openId ? null : q.id);
                    }}
                  >
                    {q.id === openId ? t("courseAdmin.questions.close") : t("courseAdmin.questions.open")}
                  </button>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
      {discarded && (
        <p className="notice" role="status">
          {t("courseAdmin.questions.discarded")}
        </p>
      )}
      {open && canAuthor && onSeed && (
        <p className="ca-meta">
          {(["similar", "harder", "easier"] as const).map((direction) => (
            <button key={direction} type="button" className="btn btn-secondary btn-sm" disabled={seedBusy} onClick={() => onSeed(open, direction)}>
              {t(`courseAdmin.questions.seed.${direction}`)}
            </button>
          ))}
        </p>
      )}
      {open && <QuestionDetail key={open.id} proposal={asProposal(open, module)} actions={actions} canApprove={false} examples={hasRole("content_owner")} />}
    </details>
  );
}
