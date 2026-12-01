import { useTranslation } from "react-i18next";
import { Link, Navigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { useCoreGet } from "../auth/useCoreGet";
import { courseFraction } from "../courses/progress";
import type { CourseProgress, CourseSummary } from "../courses/types";
import type { LearnerRecommendation } from "../dashboard/types";
import { localized } from "../ui/code";
import Icon from "../ui/Icon";
import { ArrowBox, Meter } from "../ui/marks";
import Topo from "../ui/Topo";

/** Learners land on their status; every other role lands on its first desk page. */
export default function HomePage() {
  const { hasRole } = useAuth();
  if (hasRole("learner")) return <LearnerHome />;
  if (hasRole("instructor")) return <Navigate to="/dashboard" replace />;
  if (hasRole("content_owner")) return <Navigate to="/documents" replace />;
  if (hasRole("admin")) return <Navigate to="/admin" replace />;
  if (hasRole("medical_reviewer")) return <Navigate to="/medical-review" replace />;
  return null;
}

/**
 * One status block (what to repeat, with a link to the recommended module, and the button to the
 * courses), then the learner's courses with their progress. The status comes from the learner's own
 * recommendation (LRN-04); the courses are the published courses of the learner's groups (ADR-0015).
 */
function LearnerHome() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const rec = useCoreGet<LearnerRecommendation>(`/v1/me/recommendations?lang=${lang}`);
  const catalog = useCoreGet<CourseSummary[]>("/v1/catalog/courses");

  if (catalog.state === "loading") return <p className="muted">{t("common.loading")}</p>;
  if (catalog.state === "error") return <p role="alert">{t("errors.generic")}</p>;

  const courses = catalog.data;
  if (courses.length === 0) {
    return (
      <>
        <Topo seed={3} label={t("home.mapLabel")} />
        <section className="status">
          <span className="eyebrow">{t("home.status")}</span>
          <h1>{t("home.noContent")}</h1>
          <p className="muted small">{t("courses.emptyHint")}</p>
        </section>
      </>
    );
  }

  const weak = rec.state === "ready" ? rec.data.weak_topics : [];

  return (
    <>
      <Topo seed={3} label={t("home.mapLabel")} />

      <section className={`status${weak.length > 0 ? " warn" : ""}`} aria-label={t("home.status")}>
        <span className="eyebrow">{t("home.status")}</span>
        <h1>{weak.length > 0 ? t("home.review", { count: weak.length }) : t("home.coursesTitle")}</h1>
        {weak.length === 0 && <p className="muted small">{t("home.coursesHint")}</p>}
        {weak.length > 0 && (
          <div className="review-list">
            {weak.map((topic) => (
              <Link key={topic.topic} to={`/modules/${encodeURIComponent(topic.recommended_module.id)}`}>
                <span className="grow">
                  {topic.title}
                  <small>
                    {t("recommendation.missed", { misses: topic.misses, answers: topic.answers })}
                    {` · ${topic.recommended_module.title}`}
                  </small>
                </span>
                <Icon name="arrow" size={16} />
              </Link>
            ))}
          </div>
        )}
        <Link to="/courses" className="btn btn-primary btn-block">
          <span>{t("home.openCourses")}</span>
          <ArrowBox />
        </Link>
      </section>

      <section className="stack" aria-labelledby="home-courses-title">
        <h2 id="home-courses-title">{t("courses.title")}</h2>
        <div className="list-rows">
          {courses.map((course) => (
            <CourseRow key={course.id} course={course} lang={lang} />
          ))}
        </div>
      </section>
    </>
  );
}

/** One course of the catalog with the learner's progress in it (LRN-09). The row links to the course. */
function CourseRow({ course, lang }: { course: CourseSummary; lang: "lv" | "en" }) {
  const { t } = useTranslation();
  const progress = useCoreGet<CourseProgress>(`/v1/courses/${encodeURIComponent(course.id)}/progress`);
  const done = progress.state === "ready" ? progress.data.modules_completed : 0;
  const total = progress.state === "ready" ? progress.data.modules_total : course.module_count;
  const summary =
    progress.state === "ready" ? t("courses.completedOf", { done, total }) : t("courses.moduleCount", { count: course.module_count });
  return (
    <Link to={`/courses/${encodeURIComponent(course.id)}`}>
      <span className="grow stack" style={{ gap: "0.35rem" }}>
        <span>{localized(course.title, lang)}</span>
        <Meter value={courseFraction(done, total)} label={summary} />
      </span>
      <span className="tiny faint">{summary}</span>
    </Link>
  );
}
