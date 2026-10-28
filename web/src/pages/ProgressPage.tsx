import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { useCoreGet } from "../auth/useCoreGet";
import LearnerRecommendationCard from "../quiz/LearnerRecommendation";
import type { Progress } from "../quiz/types";
import "../quiz.css";

/** The learner's lessons with status, and the one to take next (rule R1 opens it). */
export default function ProgressPage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const progress = useCoreGet<Progress>(`/v1/me/progress?lang=${lang}`);

  return (
    <div className="quiz">
      <h1>{t("progress.title")}</h1>
      <LearnerRecommendationCard />
      {progress.state === "loading" && <p className="muted">{t("common.loading")}</p>}
      {progress.state === "error" && <p role="alert">{t("errors.generic")}</p>}
      {progress.state === "ready" && progress.data.lessons.length === 0 && <p>{t("progress.empty")}</p>}
      {progress.state === "ready" && progress.data.lessons.length > 0 && (
        <ul className="cards">
          {progress.data.lessons.map((lesson) => {
            const isNext = lesson.lesson_id === progress.data.next_lesson_id;
            return (
              <li key={lesson.lesson_id} className={isNext ? "quiz-next" : undefined}>
                <div className="card-head">
                  <strong>
                    {lesson.lesson_id} {lesson.title}
                  </strong>
                  <span className="tag">
                    {lesson.locked ? t("progress.locked") : t(`progress.status.${lesson.status}`)}
                  </span>
                </div>
                {isNext && <p>{t("progress.next")}</p>}
                {lesson.last_score_percent !== null && (
                  <p className="muted">
                    {t("progress.score", { percent: lesson.last_score_percent })} ·{" "}
                    {t("progress.attempts", { count: lesson.attempts })}
                  </p>
                )}
                {!lesson.locked && (
                  <p className="quiz-actions">
                    <Link to={`/lessons/${encodeURIComponent(lesson.lesson_id)}`}>{t("progress.read")}</Link>
                    {lesson.status !== "passed" && (
                      <Link className="quiz-link-button" to={`/lessons/${encodeURIComponent(lesson.lesson_id)}/test`}>
                        {t("progress.test")}
                      </Link>
                    )}
                  </p>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
