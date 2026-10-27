import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { useCoreGet } from "../auth/useCoreGet";
import "../quiz.css";

// A lesson as core serves it (contracts/core.openapi.yaml, GET /v1/lessons/{lesson_id}).
export interface Lesson {
  id: string;
  version: number;
  lang: "lv" | "en";
  title: string;
  tier: "CLS" | "medic";
  course: { id: string; title: string };
  module: { id: string; title: string };
  topic: { id: string; title: string };
  blocks: {
    key_point: string;
    explanation: string;
    steps: string[];
    picture: { path: string; alt: string };
    common_mistake: string;
    remember: string;
  };
  source: { doc: string; date: string; section: string };
}

function Block({ id, title, children }: { id: string; title: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby={id} style={{ margin: "1.25rem 0" }}>
      <h2 id={id} style={{ fontSize: "1.1rem", margin: "0 0 0.25rem" }}>
        {title}
      </h2>
      {children}
    </section>
  );
}

/**
 * One lesson with its seven blocks (LRN-10) and its source (CNT-03), in the interface language
 * (LNG-01): the language switch in the shell changes the language and reloads the lesson.
 */
export default function LessonPage() {
  const { t, i18n } = useTranslation();
  const { lessonId = "" } = useParams();
  const lang = i18n.language === "en" ? "en" : "lv";
  const lesson = useCoreGet<Lesson>(`/v1/lessons/${encodeURIComponent(lessonId)}?lang=${lang}`);

  if (lesson.state === "loading") return <p className="muted">{t("common.loading")}</p>;
  if (lesson.state === "error") {
    return <p role="alert">{lesson.status === 404 ? t("lesson.notFound") : t("errors.generic")}</p>;
  }
  return <LessonBody lesson={lesson.data} lang={lang} />;
}

function LessonBody({ lesson, lang }: { lesson: Lesson; lang: string }) {
  const { t } = useTranslation();
  const { hasRole } = useAuth();
  const { blocks, source } = lesson;
  const p = `lesson-${lesson.id}`;
  return (
    <article lang={lang}>
      <p className="muted">
        {lesson.course.title} / {lesson.module.title} / {lesson.topic.title}
      </p>
      <h1>
        {lesson.id} {lesson.title}
      </h1>
      <Block id={`${p}-key-point`} title={t("lesson.keyPoint")}>
        <p style={{ fontWeight: 600 }}>{blocks.key_point}</p>
      </Block>
      <Block id={`${p}-explanation`} title={t("lesson.explanation")}>
        <p>{blocks.explanation}</p>
      </Block>
      <Block id={`${p}-steps`} title={t("lesson.steps")}>
        <ol>
          {blocks.steps.map((step, i) => (
            <li key={i}>{step}</li>
          ))}
        </ol>
      </Block>
      <Block id={`${p}-picture`} title={t("lesson.picture")}>
        <figure style={{ margin: 0, padding: "1rem", border: "1px dashed #999" }}>
          <figcaption>{blocks.picture.alt}</figcaption>
          <small className="muted">{blocks.picture.path}</small>
        </figure>
      </Block>
      <Block id={`${p}-common-mistake`} title={t("lesson.commonMistake")}>
        <p>{blocks.common_mistake}</p>
      </Block>
      <Block id={`${p}-remember`} title={t("lesson.remember")}>
        <p>{blocks.remember}</p>
      </Block>
      <footer>
        <Block id={`${p}-source`} title={t("lesson.source")}>
          <p>{t("lesson.sourceLine", { doc: source.doc, date: source.date, section: source.section })}</p>
          <small className="muted">{t("lesson.version", { version: lesson.version })}</small>
        </Block>
      </footer>
      {hasRole("learner") && (
        <p>
          <Link className="quiz-link-button" to={`/lessons/${encodeURIComponent(lesson.id)}/test`}>
            {t("quiz.takeTest")}
          </Link>
        </p>
      )}
    </article>
  );
}
