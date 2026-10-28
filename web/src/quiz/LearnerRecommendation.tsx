import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { useCoreGet } from "../auth/useCoreGet";
import type { LearnerRecommendation } from "../dashboard/types";

/** The learner's own recommendation (LRN-04): weak topics and lessons to read again. A suggestion. */
export default function LearnerRecommendationCard() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const rec = useCoreGet<LearnerRecommendation>(`/v1/me/recommendations?lang=${lang}`);
  if (rec.state !== "ready" || rec.data.weak_topics.length === 0) return null;
  return (
    <section className="notice" aria-labelledby="rec-title">
      <h2 id="rec-title">{t("recommendation.title")}</h2>
      <p>{t("recommendation.intro", { count: rec.data.threshold })}</p>
      <ul>
        {rec.data.weak_topics.map((weak) => (
          <li key={weak.topic}>
            <strong>{weak.topic}</strong> {t("recommendation.missed", { misses: weak.misses, answers: weak.answers })}
          </li>
        ))}
      </ul>
      <p>{t("recommendation.readAgain")}</p>
      <ul>
        {rec.data.review_lessons.map((lesson) => (
          <li key={lesson.id}>
            <Link to={`/lessons/${encodeURIComponent(lesson.id)}`}>
              {lesson.id} {lesson.title}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
