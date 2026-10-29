import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import { useCoreGet } from "../auth/useCoreGet";
import type { AnswerResult, LessonContext } from "./types";

/**
 * The cited-answer flow behind the AI helper and the search page's "answer this" button:
 * POST /v1/answer, the result or a refusal, and whether an administrator switched the AI off (SCN-06).
 */
export function useAnswer() {
  const { i18n } = useTranslation();
  const { knowledge } = useAuth();
  const status = useCoreGet<{ enabled: boolean }>("/v1/ai/status");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [result, setResult] = useState<AnswerResult | null>(null);
  const off = status.state === "ready" && !status.data.enabled;
  const language = i18n.language.startsWith("en") ? "en" : "lv";

  const ask = useCallback(
    async (question: string, context?: LessonContext) => {
      setBusy(true);
      setFailed(false);
      try {
        setResult(
          await knowledge<AnswerResult>("/v1/answer", {
            method: "POST",
            body: JSON.stringify({ question, language, ...(context ? { context } : {}) }),
          }),
        );
      } catch (error) {
        setResult(null);
        setFailed(!(error instanceof ApiError) || error.status !== 401);
      } finally {
        setBusy(false);
      }
    },
    [knowledge, language],
  );

  const clear = useCallback(() => {
    setResult(null);
    setFailed(false);
  }, []);

  return { ask, clear, busy, failed, result, off };
}
