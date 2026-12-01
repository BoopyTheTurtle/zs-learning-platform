import { FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import { useCoreGet } from "../auth/useCoreGet";
import AnswerView from "../knowledge/AnswerView";
import { ArrowBox } from "../ui/marks";
import type { TutorConversation, TutorTurn } from "./types";

type Failure = "graded_open" | "off" | "limit" | "other";

function failureOf(error: unknown): Failure {
  if (!(error instanceof ApiError)) return "other";
  if (error.status === 409 && error.body?.code === "graded_attempt_open") return "graded_open";
  if (error.status === 503 && error.body?.code === "ai_disabled") return "off";
  if (error.status === 429) return "limit";
  return "other";
}

/**
 * After a submitted test the learner asks the assistant about one answer (AST-03). The first
 * question opens a conversation about that answer (the question's text and source page are its
 * context); a follow-up continues it, and core sends the previous turn on. Only the learner reads
 * the conversation (SEC-19). While a graded test is open the tutor stays silent: core answers 409
 * and the panel says so (PRN-07). The tutor never changes a grade.
 */
export default function AskAboutAnswer({ answerId }: { answerId: string }) {
  const { t, i18n } = useTranslation();
  const { post } = useAuth();
  const status = useCoreGet<{ enabled: boolean }>("/v1/ai/status");
  const off = status.state === "ready" && !status.data.enabled;
  const language = i18n.language.startsWith("en") ? "en" : "lv";
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [turns, setTurns] = useState<TutorTurn[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);
  const field = useId();

  async function submit(event: FormEvent) {
    event.preventDefault();
    const words = question.trim();
    if (!words || busy || off) return;
    setBusy(true);
    setFailure(null);
    try {
      if (conversationId === null) {
        const made = await post<TutorConversation>(`/v1/tutor/conversations?lang=${language}`, {
          question: words,
          context: { answer_id: answerId },
        });
        setConversationId(made.id);
        setTurns(made.turns);
      } else {
        const turn = await post<TutorTurn>(`/v1/tutor/conversations/${conversationId}/turns?lang=${language}`, {
          question: words,
        });
        setTurns((all) => [...all, turn]);
      }
      setQuestion("");
    } catch (error) {
      setFailure(failureOf(error));
    } finally {
      setBusy(false);
    }
  }

  const last = turns[turns.length - 1];
  return (
    <section className="tutor-ask" aria-label={t("tutor.title")}>
      <h3 className="section-title">{t("tutor.title")}</h3>
      {off ? (
        <p className="notice warn" role="status">
          {t("tutor.off")}
        </p>
      ) : (
        <form onSubmit={submit} className="ask">
          <label htmlFor={field}>{turns.length === 0 ? t("tutor.label") : t("tutor.followUp")}</label>
          <textarea id={field} rows={2} maxLength={1000} value={question} onChange={(e) => setQuestion(e.target.value)} />
          <button type="submit" className="btn btn-secondary btn-sm" disabled={busy || !question.trim()}>
            <span>{busy ? t("tutor.asking") : t("tutor.ask")}</span>
            <ArrowBox />
          </button>
        </form>
      )}
      {turns.slice(0, -1).map((turn) => (
        <div key={turn.id} className="tutor-turn">
          <p>
            <span className="muted">{t("tutor.you")}: </span>
            {turn.question}
          </p>
          <p>{turn.answer.answer ?? turn.answer.refusal?.message}</p>
        </div>
      ))}
      {last && (
        <div className="tutor-turn" aria-live="polite">
          <p>
            <span className="muted">{t("tutor.you")}: </span>
            {last.question}
          </p>
          <AnswerView result={last.answer} />
        </div>
      )}
      {failure && (
        <p role="alert" className="error small">
          {t(`tutor.error.${failure}`)}
        </p>
      )}
    </section>
  );
}
