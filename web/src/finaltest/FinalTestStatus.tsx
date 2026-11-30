import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { CourseProgress, FinalTestProgress, ModuleProgress } from "../courses/types";

/** The open attempt is the learner's last: every attempt is used, and core still calls the test open. */
export function lastAttemptOpen(final: FinalTestProgress): boolean {
  return final.state === "open" && final.max_attempts !== null && final.attempts_used >= final.max_attempts;
}

/** The first module the learner has not completed, in learning order. */
export function nextModule(progress: CourseProgress): ModuleProgress | null {
  return progress.modules.find((m) => m.status !== "completed") ?? null;
}

interface Props {
  progress: CourseProgress;
  final: FinalTestProgress;
  /** The test's pass mark, when it has loaded. */
  passMark: number | null;
}

/**
 * What core says about the learner's final test (LRN-09), in words: locked with the reason and the
 * module to go on with, open with the attempts left, passed with the result, or out of attempts
 * with the result and whom to ask. Passing completes the course by rule only; an instructor
 * confirms competence (LRN-13). The course page and the test page both show it.
 */
export default function FinalTestStatus({ progress, final, passMark }: Props) {
  const { t } = useTranslation();
  const next = nextModule(progress);

  if (final.state === "locked") {
    return (
      <>
        <p>{t("finalTest.locked")}</p>
        <p className="muted">{t("finalTest.lockedCount", { done: progress.modules_completed, total: progress.modules_total })}</p>
        {next && (
          <p>
            <Link className="btn btn-secondary btn-sm" to={`/modules/${next.module_id}`}>
              {t("finalTest.continueModule", { n: next.position })}
            </Link>
          </p>
        )}
      </>
    );
  }
  if (final.state === "passed") {
    return (
      <>
        <p>
          <span className="badge badge-ok">{t("dashboard.finalTest.passed")}</span>
        </p>
        <p>{final.best_score_percent === null ? t("finalTest.passedNoScore") : t("finalTest.passed", { score: final.best_score_percent })}</p>
        <p className="muted">{t("finalTest.instructorConfirms")}</p>
      </>
    );
  }
  if (final.state === "exhausted") {
    return (
      <>
        <p>{t("finalTest.exhausted")}</p>
        {final.best_score_percent !== null && <p>{t("finalTest.best", { score: final.best_score_percent })}</p>}
        <p className="notice">{t("finalTest.askInstructor")}</p>
      </>
    );
  }
  return (
    <>
      <p>{lastAttemptOpen(final) ? t("finalTest.lastOpen") : t("finalTest.ready")}</p>
      <p className="muted">
        {passMark !== null && <span>{t("finalTest.passMark", { mark: passMark })} </span>}
        {final.max_attempts === null ? (
          <span>{t("finalTest.unlimited")}</span>
        ) : (
          !lastAttemptOpen(final) && <span>{t("finalTest.attemptsLeft", { left: final.max_attempts - final.attempts_used, max: final.max_attempts })}</span>
        )}
        {final.best_score_percent !== null && <span> {t("finalTest.bestSoFar", { score: final.best_score_percent })}</span>}
      </p>
    </>
  );
}
