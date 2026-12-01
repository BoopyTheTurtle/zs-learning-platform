import { useState } from "react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";

type State = "open" | "saving" | "done" | "already" | "failed";

/**
 * "Did the answer help?" (ANA-03). One rating per answer; the answer's own ID is the only link,
 * so the service knows no user. A second rating answers 409, shown as "already rated".
 */
export default function RateAnswer({ answerId }: { answerId: string }) {
  const { t } = useTranslation();
  const { knowledge } = useAuth();
  const [state, setState] = useState<State>("open");

  async function rate(rating: "helpful" | "not_helpful") {
    setState("saving");
    try {
      await knowledge(`/v1/answers/${answerId}/rating`, { method: "POST", body: JSON.stringify({ rating }) });
      setState("done");
    } catch (error) {
      setState(error instanceof ApiError && error.status === 409 ? "already" : "failed");
    }
  }

  if (state === "done") return <p className="small muted" role="status">{t("assistant.rateThanks")}</p>;
  if (state === "already") return <p className="small muted" role="status">{t("assistant.rateAlready")}</p>;
  return (
    <div className="row wrap rate-answer" role="group" aria-label={t("assistant.rateQuestion")}>
      <span className="small muted">{t("assistant.rateQuestion")}</span>
      <button type="button" className="btn" disabled={state === "saving"} onClick={() => void rate("helpful")}>
        {t("assistant.rateHelpful")}
      </button>
      <button type="button" className="btn" disabled={state === "saving"} onClick={() => void rate("not_helpful")}>
        {t("assistant.rateNotHelpful")}
      </button>
      {state === "failed" && <span role="alert" className="small">{t("assistant.rateFailed")}</span>}
    </div>
  );
}
