import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { useCoreGet } from "../auth/useCoreGet";
import { courseFraction, missingPositions, moduleState } from "../courses/progress";
import type { Course, CourseProgress, ModuleProgress } from "../courses/types";
import FinalTestPanel from "../finaltest/FinalTestPanel";
import { localized } from "../ui/code";
import { Meter } from "../ui/marks";
import "../courses.css";

type Translate = (key: string, options?: Record<string, unknown>) => string;

function stateLabel(t: Translate, progress: ModuleProgress | undefined, pageCount: number | null): string {
  const state = moduleState(progress);
  if (!progress || state === "not_started") return t("courses.state.not_started");
  if (state === "test_passed") {
    return t("courses.state.test_passed", { score: progress.test.best_score_percent ?? progress.test.last_score_percent ?? 0 });
  }
  return t("courses.state.in_progress", { viewed: progress.slides_viewed, total: progress.slide_count ?? pageCount ?? "?" });
}

/**
 * One course: the title, an overall progress bar, its modules in order with their states, and the
 * final test when the course has one (LRN-09, LRN-10).
 */
export default function CoursePage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const { courseId = "" } = useParams();
  const course = useCoreGet<Course>(`/v1/courses/${encodeURIComponent(courseId)}`);
  const progress = useCoreGet<CourseProgress>(`/v1/courses/${encodeURIComponent(courseId)}/progress`);

  const back = (
    <Link className="back" to="/courses">
      ← {t("courses.title")}
    </Link>
  );

  if (course.state === "loading") return <p className="muted">{t("common.loading")}</p>;
  if (course.state === "error") {
    return (
      <>
        {back}
        <p role="alert" className="error">{course.status === 404 ? t("courses.notFound") : t("errors.generic")}</p>
      </>
    );
  }

  const { data } = course;
  const byModule = new Map<string, ModuleProgress>(
    progress.state === "ready" ? progress.data.modules.map((m) => [m.module_id, m]) : [],
  );
  const completed = progress.state === "ready" ? progress.data.modules_completed : 0;
  const total = progress.state === "ready" ? progress.data.modules_total : data.modules.length;
  const gaps = missingPositions(data.modules);
  const summary = t("courses.completedOf", { done: completed, total });

  return (
    <>
      {back}
      <header className="course-head">
        <h1>{localized(data.title, lang)}</h1>
        {data.description && localized(data.description, lang) && <p className="muted">{localized(data.description, lang)}</p>}
        <div className="readbar">
          <Meter value={courseFraction(completed, total)} label={summary} />
          <span className="tiny faint" aria-live="polite">
            {progress.state === "loading" ? t("common.loading") : summary}
          </span>
        </div>
        {progress.state === "error" && <p className="small error">{t("courses.progressError")}</p>}
      </header>

      {data.safety_critical && data.medical_review === "not_performed" && (
        <p className="notice small">{t("courses.medicalNotReviewed")}</p>
      )}
      {gaps.length > 0 && (
        <p className="notice small" role="note">
          {t("courses.missing", { count: gaps.length, list: gaps.join(", ") })}
        </p>
      )}
      {data.modules.length === 0 && (
        <div className="panel">
          <p>{t("courses.noModules")}</p>
        </div>
      )}

      <ol className="module-list" aria-label={t("courses.modules")}>
        {data.modules.map((module) => {
          const mp = byModule.get(module.id);
          const state = moduleState(mp);
          return (
            <li key={module.id}>
              <Link className={`module-row is-${state}`} to={`/modules/${module.id}`}>
                <span className="module-num mono">{module.position}</span>
                <span className="grow module-title">{localized(module.title, lang)}</span>
                <span className="module-state">{stateLabel(t, mp, module.page_count)}</span>
              </Link>
            </li>
          );
        })}
      </ol>

      {data.modules.length > 0 && (
        <section className="module-test panel" aria-labelledby="course-practice-title">
          <h2 id="course-practice-title" className="section-title">{t("practice.title")}</h2>
          <p className="muted small">{t("practice.courseHint")} {t("practice.safe")}</p>
          <Link className="btn btn-secondary btn-block" to={`/courses/${data.id}/practice`}>
            {t("practice.startCourse")}
          </Link>
        </section>
      )}

      {data.final_test_id && <FinalTestPanel courseId={data.id} finalTestId={data.final_test_id} progress={progress} />}
    </>
  );
}
