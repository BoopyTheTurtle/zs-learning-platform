import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { Load } from "../auth/useCoreGet";
import { useCoreGet } from "../auth/useCoreGet";
import type { CourseProgress } from "../courses/types";
import type { TestInfo } from "../moduletest/types";
import FinalTestStatus, { lastAttemptOpen } from "./FinalTestStatus";

interface Props {
  courseId: string;
  finalTestId: string;
  progress: Load<CourseProgress>;
}

/**
 * The final test on the course page (LRN-09): its state for this learner and, while it is open,
 * the way to the test page. Core decides the state (GET /v1/courses/{id}/progress); the pass mark
 * comes from GET /v1/tests/{id}. Nothing here starts an attempt: attempts are limited.
 */
export default function FinalTestPanel({ courseId, finalTestId, progress }: Props) {
  const { t } = useTranslation();
  const test = useCoreGet<TestInfo>(`/v1/tests/${encodeURIComponent(finalTestId)}`);
  const final = progress.state === "ready" ? progress.data.final_test : null;
  const to = `/courses/${courseId}/final-test`;

  return (
    <section className="panel final-test" aria-labelledby="final-test-heading">
      <h2 id="final-test-heading">{t("finalTest.title")}</h2>
      {progress.state === "loading" && <p className="muted">{t("common.loading")}</p>}
      {(progress.state === "error" || (progress.state === "ready" && !final)) && (
        <>
          <p className="small error">{t("finalTest.stateError")}</p>
          <p>
            <Link className="btn btn-secondary btn-sm" to={to}>
              {t("finalTest.open")}
            </Link>
          </p>
        </>
      )}
      {progress.state === "ready" && final && (
        <>
          <FinalTestStatus progress={progress.data} final={final} passMark={test.state === "ready" ? test.data.pass_mark_percent : null} />
          {final.state === "open" && (
            <p>
              <Link className="btn btn-primary" to={to}>
                {lastAttemptOpen(final) ? t("finalTest.resume") : t("finalTest.take")}
              </Link>
            </p>
          )}
        </>
      )}
    </section>
  );
}
