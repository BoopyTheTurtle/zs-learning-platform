import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import type { Clearance } from "../auth/types";
import { REJECT_REASONS } from "./review";
import type { RejectReason, VersionDetail } from "./review";
import { CLASSIFICATIONS } from "./types";

type Busy = null | "approve" | "reject" | "classify";

function useElapsed(active: boolean): number {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    if (!active) return setSeconds(0);
    const started = Date.now();
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => clearInterval(timer);
  }, [active]);
  return seconds;
}

/**
 * Classification, approval, and rejection for a version in review. Approval embeds every chunk
 * through the model gateway before it answers, so it can take a minute; the buttons stay off and
 * a counter runs until the service replies. Every request names a code in its error, and the
 * code picks the message.
 */
export default function ReviewDecision({ version, onChanged }: { version: VersionDetail; onChanged: () => void }) {
  const { t } = useTranslation();
  const { knowledge, user } = useAuth();
  const [busy, setBusy] = useState<Busy>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [level, setLevel] = useState<Clearance>(version.classification);
  const [reason, setReason] = useState<RejectReason | "">("");
  const elapsed = useElapsed(busy === "approve");

  // A curator cannot classify above their own clearance, so the list stops there.
  const limit = CLASSIFICATIONS.indexOf(user?.clearance ?? "public");
  const levels = CLASSIFICATIONS.filter((_, index) => index <= limit);

  async function run(action: Exclude<Busy, null>, call: () => Promise<unknown>, done: string) {
    setBusy(action);
    setError(null);
    setNotice(null);
    try {
      await call();
      setNotice(done);
      onChanged();
    } catch (failure) {
      const code = failure instanceof ApiError ? failure.body?.code : undefined;
      setError((code && t(`review.errors.${code}`, { defaultValue: "" })) || t("errors.generic"));
    } finally {
      setBusy(null);
    }
  }

  const approve = () =>
    run("approve", () => knowledge(`/v1/versions/${version.id}/approve`, { method: "POST" }), t("review.approved"));
  const classify = () =>
    run(
      "classify",
      () =>
        knowledge(`/v1/versions/${version.id}/classification`, {
          method: "PUT",
          body: JSON.stringify({ classification: level }),
        }),
      t("review.classified"),
    );
  const reject = () =>
    run(
      "reject",
      () => knowledge(`/v1/versions/${version.id}/reject`, { method: "POST", body: JSON.stringify({ reason }) }),
      t("review.rejected"),
    );

  if (version.status !== "in_review") {
    return (
      <section aria-labelledby="decision-heading">
        <h2 id="decision-heading">{t("review.decisionHeading")}</h2>
        <p>{t("review.closed", { status: t(`documents.status.${version.status}`) })}</p>
        {version.reject_reason && <p className="muted">{t(`review.reasons.${version.reject_reason}`)}</p>}
        {notice && (
          <p role="status" className="notice">
            {notice}
          </p>
        )}
      </section>
    );
  }

  const disabled = busy !== null;
  return (
    <section aria-labelledby="decision-heading" aria-busy={disabled}>
      <h2 id="decision-heading">{t("review.decisionHeading")}</h2>

      <div className="review-decision">
        <label>
          <span>{t("review.classification")}</span>
          <select value={level} disabled={disabled} onChange={(event) => setLevel(event.target.value as Clearance)}>
            {levels.map((value) => (
              <option key={value} value={value}>
                {t(`clearance.${value}`)}
              </option>
            ))}
          </select>
        </label>
        <button type="button" disabled={disabled || level === version.classification} onClick={classify}>
          {busy === "classify" ? t("review.classifying") : t("review.classify")}
        </button>
      </div>

      <p className="muted">{t("review.approveHint")}</p>
      <div className="actions">
        <button type="button" disabled={disabled || level !== version.classification} onClick={approve}>
          {busy === "approve" ? t("review.approving", { seconds: elapsed }) : t("review.approve")}
        </button>
      </div>
      {level !== version.classification && <p className="muted">{t("review.saveFirst")}</p>}

      <div className="review-decision">
        <label>
          <span>{t("review.reason")}</span>
          <select value={reason} disabled={disabled} onChange={(event) => setReason(event.target.value as RejectReason)}>
            <option value="">{t("review.chooseReason")}</option>
            {REJECT_REASONS.map((value) => (
              <option key={value} value={value}>
                {t(`review.reasons.${value}`)}
              </option>
            ))}
          </select>
        </label>
        <button type="button" disabled={disabled || reason === ""} onClick={reject}>
          {busy === "reject" ? t("review.rejecting") : t("review.reject")}
        </button>
      </div>

      {busy === "approve" && (
        <p role="status" className="notice">
          {t("review.approveProgress")}
        </p>
      )}
      {notice && (
        <p role="status" className="notice">
          {notice}
        </p>
      )}
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
    </section>
  );
}
