import { useTranslation } from "react-i18next";
import { Link, Navigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { useCoreGet } from "../auth/useCoreGet";
import type { LearnerRecommendation } from "../dashboard/types";
import type { CourseList } from "../learn/types";
import type { LessonProgress, Progress } from "../quiz/types";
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
  return null;
}

/**
 * One status block (what to repeat, with direct links, and the button to go on), then progress
 * by module. The status comes from the learner's own recommendation (LRN-04) and progress.
 */
function LearnerHome() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const progress = useCoreGet<Progress>(`/v1/me/progress?lang=${lang}`);
  const rec = useCoreGet<LearnerRecommendation>(`/v1/me/recommendations?lang=${lang}`);
  const courses = useCoreGet<CourseList>("/v1/courses");
  const catalog = useCoreGet<{ id: string }[]>("/v1/catalog/courses");

  if (progress.state === "loading") return <p className="muted">{t("common.loading")}</p>;
  if (progress.state === "error") return <p role="alert">{t("errors.generic")}</p>;

  const lessons = progress.data.lessons;
  if (lessons.length === 0) {
    // The lesson flow is empty, but a published course (ADR-0015) is the learner's content.
    const hasCourses = catalog.state === "ready" && catalog.data.length > 0;
    return (
      <>
        <Topo seed={3} label={t("home.mapLabel")} />
        <section className="status">
          <span className="eyebrow">{t("home.status")}</span>
          <h1>{hasCourses ? t("home.coursesTitle") : t("home.noContent")}</h1>
          <p className="muted small">{hasCourses ? t("home.coursesHint") : t("home.noContentHint")}</p>
          {hasCourses && (
            <Link to="/courses" className="btn btn-primary btn-block">
              <span>{t("home.openCourses")}</span>
              <ArrowBox />
            </Link>
          )}
        </section>
      </>
    );
  }

  const passed = lessons.filter((lesson) => lesson.status === "passed").length;
  const weak = rec.state === "ready" ? rec.data.weak_topics : [];
  const next = lessons.find((lesson) => lesson.lesson_id === progress.data.next_lesson_id);
  const headline =
    weak.length > 0
      ? t("home.review", { count: weak.length })
      : passed === lessons.length
        ? t("home.allDone")
        : t("home.going");
  const scored = lessons.filter((lesson) => lesson.last_score_percent !== null);
  const average = scored.length
    ? Math.round(scored.reduce((sum, lesson) => sum + (lesson.last_score_percent ?? 0), 0) / scored.length)
    : null;
  const modules = courses.state === "ready" ? courses.data.courses.flatMap((course) => course.modules) : [];

  return (
    <>
      <Topo seed={3} label={t("home.mapLabel")} />

      <section className={`status${weak.length > 0 ? " warn" : ""}`} aria-label={t("home.status")}>
        <span className="eyebrow">{t("home.status")}</span>
        <h1>{headline}</h1>
        <p className="small muted">{t("home.passedOf", { passed, total: lessons.length })}</p>
        {weak.length > 0 && (
          <div className="review-list">
            {weak.map((topic) => {
              const target = topic.lessons[0];
              return (
                <Link key={topic.topic} to={target ? `/lessons/${encodeURIComponent(target.id)}` : "/learn"}>
                  <span className="grow">
                    {topic.topic}
                    <small>
                      {t("recommendation.missed", { misses: topic.misses, answers: topic.answers })}
                      {target ? ` · ${target.id} ${target.title}` : ""}
                    </small>
                  </span>
                  <Icon name="arrow" size={16} />
                </Link>
              );
            })}
          </div>
        )}
        {next && (
          <Link to={`/lessons/${encodeURIComponent(next.lesson_id)}`} className="btn btn-primary btn-block">
            <span>{t("home.continue", { title: `${next.lesson_id} ${next.title}` })}</span>
            <ArrowBox />
          </Link>
        )}
      </section>

      <section className="stack" aria-label={t("home.byModule")}>
        <h2>{t("home.byModule")}</h2>
        <div className="stat-row">
          <div>
            <span className="eyebrow">{t("home.material")}</span>
            <span className="figure">
              {Math.round((passed / lessons.length) * 100)}
              <small>%</small>
            </span>
          </div>
          <div>
            <span className="eyebrow">{t("home.testAverage")}</span>
            <span className="figure">
              {average ?? "—"}
              {average !== null && <small>%</small>}
            </span>
          </div>
        </div>
        <div className="list-rows">
          {groupByModule(lessons).map(([moduleId, items]) => {
            const module = modules.find((m) => m.id === moduleId);
            const done = items.filter((lesson) => lesson.status === "passed").length;
            return (
              <Link key={moduleId} to="/learn">
                <span className="grow stack" style={{ gap: "0.35rem" }}>
                  <span>{module ? localized(module.title, lang) : moduleId}</span>
                  <Meter value={(done / items.length) * 100} label={t("home.passedOf", { passed: done, total: items.length })} />
                </span>
                <span className="tiny faint">{t("home.passedShort", { passed: done, total: items.length })}</span>
              </Link>
            );
          })}
        </div>
      </section>
    </>
  );
}

function groupByModule(lessons: LessonProgress[]): [string, LessonProgress[]][] {
  const groups = new Map<string, LessonProgress[]>();
  for (const lesson of lessons) groups.set(lesson.module_id, [...(groups.get(lesson.module_id) ?? []), lesson]);
  return [...groups.entries()];
}
