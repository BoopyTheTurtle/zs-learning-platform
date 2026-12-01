import { FormEvent, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { ArrowBox } from "../ui/marks";
import AnswerView from "./AnswerView";
import { useAnswer } from "./useAnswer";

/**
 * A learner asks about the slide in front of them. The question goes to the answer route scoped
 * to the module's document and the open slide: the answer comes from that document, that slide
 * first, under the learner's clearance (AST-03, AST-05, SEC-03). A new slide clears the last answer.
 */
export default function AskAboutSlide({ documentId, page }: { documentId: string; page: number }) {
  const { t } = useTranslation();
  const { ask, clear, busy, failed, result, off } = useAnswer();
  const [question, setQuestion] = useState("");

  useEffect(() => clear(), [page, clear]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!question.trim() || busy || off) return;
    void ask(question.trim(), { document_id: documentId, page });
  }

  return (
    <section className="module-test panel" aria-labelledby="ask-slide-title">
      <h2 id="ask-slide-title" className="section-title">{t("courses.askSlide.title")}</h2>
      <p className="muted small">{t("courses.askSlide.hint", { page })}</p>
      {off ? (
        <p className="notice warn" role="status">{t("courses.askSlide.off")}</p>
      ) : (
        <form onSubmit={submit} className="ask">
          <label htmlFor="ask-slide-question">{t("courses.askSlide.label", { page })}</label>
          <textarea
            id="ask-slide-question"
            rows={2}
            maxLength={1000}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
          />
          <button type="submit" className="btn btn-secondary btn-block" disabled={busy || !question.trim()}>
            <span>{busy ? t("courses.askSlide.asking") : t("courses.askSlide.ask")}</span>
            <ArrowBox />
          </button>
        </form>
      )}
      <div className="stack-lg" aria-live="polite">
        {failed && <p role="alert">{t("errors.generic")}</p>}
        {result && <AnswerView result={result} />}
      </div>
    </section>
  );
}
