import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { useCoreGet } from "../auth/useCoreGet";
import type { CourseList } from "../learn/types";
import type { LessonProgress, Progress } from "../quiz/types";
import { localized } from "../ui/code";
import { Meter } from "../ui/marks";

/** Mācības: the approved course, module by module, with each lesson's status (rule R1 locks the next). */
export default function LearnPage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const courses = useCoreGet<CourseList>("/v1/courses");
  const progress = useCoreGet<Progress>(`/v1/me/progress?lang=${lang}`);

  if (courses.state === "loading" || progress.state === "loading") return <p className="muted">{t("common.loading")}</p>;
  if (courses.state === "error" || progress.state === "error") return <p role="alert">{t("errors.generic")}</p>;

  const byLesson = new Map<string, LessonProgress>(progress.data.lessons.map((lesson) => [lesson.lesson_id, lesson]));
  const modules = courses.data.courses.flatMap((course) => course.modules);

  return (
    <>
      <h1>{t("learn.title")}</h1>
      {modules.length === 0 && (
        <div className="panel">
          <p>{t("learn.empty")}</p>
          <p className="muted small">{t("learn.emptyHint")}</p>
        </div>
      )}
      {modules.map((module, index) => {
        const lessons = module.topics.flatMap((topic) => topic.lessons);
        const done = lessons.filter((lesson) => byLesson.get(lesson.id)?.status === "passed").length;
        return (
          <section key={module.id} className="module" aria-labelledby={`module-${module.id}`}>
            <header>
              <span className="eyebrow">{t("learn.module", { n: index + 1 })}</span>
              <h2 id={`module-${module.id}`}>{localized(module.title, lang)}</h2>
              <div className="readbar">
                <Meter value={lessons.length ? (done / lessons.length) * 100 : 0} label={t("learn.passedOf", { passed: done, total: lessons.length })} />
                <span className="tiny faint">{t("learn.passedOf", { passed: done, total: lessons.length })}</span>
              </div>
            </header>
            {module.topics.map((topic) => (
              <div key={topic.id} className="stack" style={{ gap: "0.2rem" }}>
                <h3 className="section-title topic-title">{localized(topic.title, lang)}</h3>
                <ul className="lessons">
                  {topic.lessons.map((lesson) => {
                    const state = byLesson.get(lesson.id);
                    const locked = !state || state.locked;
                    const label = locked
                      ? t("progress.locked")
                      : t(`progress.status.${state.status}`) +
                        (state.last_score_percent !== null ? ` · ${state.last_score_percent}%` : "");
                    const body = (
                      <>
                        <span className="mono">{lesson.id}</span>
                        <span className="grow">{localized(lesson.title, lang)}</span>
                        <span className={`state${state?.status === "passed" ? " passed" : ""}`}>{label}</span>
                      </>
                    );
                    return (
                      <li key={lesson.id}>
                        {locked ? (
                          <div className="is-locked" aria-disabled="true">
                            {body}
                          </div>
                        ) : (
                          <Link to={`/lessons/${encodeURIComponent(lesson.id)}`}>{body}</Link>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </div>
            ))}
          </section>
        );
      })}
    </>
  );
}
