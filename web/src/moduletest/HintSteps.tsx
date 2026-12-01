import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import PageViewer from "../knowledge/PageViewer";
import type { Hint, TestQuestion } from "./types";

interface Props {
  attemptId: string;
  question: TestQuestion;
  lang: "lv" | "en";
  disabled?: boolean;
}

const STEPS = [1, 2, 3] as const;

/**
 * Help on one practice question, in three steps the learner asks for (AST-04, #227): a nudge, the
 * slide to read, then the approved explanation. Every step is approved content, except that the
 * nudge may be one AI-written sentence, which is labeled. The third step marks the answer as
 * assisted, and the button says so before the learner takes it. Hints exist in practice only.
 */
export default function HintSteps({ attemptId, question, lang, disabled }: Props) {
  const { t } = useTranslation();
  const { post } = useAuth();
  const [hints, setHints] = useState<Partial<Record<number, Hint>>>({});
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [page, setPage] = useState<number | null>(null);

  async function ask(step: number) {
    setBusy(true);
    setFailed(false);
    try {
      const hint = await post<Hint>(
        `/v1/test-attempts/${attemptId}/questions/${encodeURIComponent(question.id)}/hints?lang=${lang}`,
        { step },
      );
      setHints((current) => ({ ...current, [step]: hint }));
      if (hint.source) setPage(hint.source.page);
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }

  const nudge = hints[1];
  const slide = hints[2];
  const explained = hints[3];
  return (
    <section className="panel practice-hints" aria-label={t("practice.hint.title")}>
      <h2 className="section-title">{t("practice.hint.title")}</h2>
      <div className="quiz-actions">
        {STEPS.map((step) => (
          <button key={step} type="button" className="btn btn-secondary btn-sm" disabled={busy || disabled || hints[step] !== undefined} onClick={() => void ask(step)}>
            {t(`practice.hint.step${step}`)}
          </button>
        ))}
      </div>
      {!explained && <p className="muted small">{t("practice.hint.step3Note")}</p>}
      {failed && <p role="alert">{t("errors.generic")}</p>}

      {nudge && nudge.origin === "ai" && (
        <p className="notice mt-note">
          <span className="badge">{t("practice.hint.aiWritten")}</span> {nudge.text}
        </p>
      )}
      {nudge && nudge.origin !== "ai" && (
        <div className="notice mt-note">
          <p>{nudge.topics.length > 0 ? t("practice.hint.topics", { list: nudge.topics.join(", ") }) : t("practice.hint.noTopics")}</p>
          {nudge.outcome && <p>{t("practice.hint.outcome", { outcome: nudge.outcome })}</p>}
        </div>
      )}
      {slide?.source && page !== null && (
        <>
          <p className="muted small">{t("practice.hint.slide", { page: slide.source.page })}</p>
          <PageViewer versionId={slide.source.version_id} page={page} onPageChange={setPage} />
        </>
      )}
      {explained && (
        <div className="notice mt-note">
          <p>
            <span className="muted">{t("quiz.why")}: </span>
            {explained.explanation}
          </p>
          <p className="small">
            <span className="badge">{t("practice.assisted")}</span> {t("practice.hint.assistedNote")}
          </p>
        </div>
      )}
    </section>
  );
}
