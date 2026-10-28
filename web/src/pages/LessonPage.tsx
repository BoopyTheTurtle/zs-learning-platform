import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { useCoreGet } from "../auth/useCoreGet";
import AuthImage from "../quiz/AuthImage";
import { pictureUrl } from "../ui/code";
import Icon from "../ui/Icon";
import { ArrowBox } from "../ui/marks";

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

function Section({ n, id, title, children }: { n: number; id: string; title: string; children: ReactNode }) {
  return (
    <section className="lesson-sec" aria-labelledby={id}>
      <h2 id={id}>
        <span className="mono">{String(n).padStart(2, "0")}</span>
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
    return (
      <>
        <BackLink />
        <p role="alert">{lesson.status === 404 ? t("lesson.notFound") : t("errors.generic")}</p>
      </>
    );
  }
  return <LessonBody lesson={lesson.data} lang={lang} />;
}

function BackLink() {
  const { t } = useTranslation();
  const { hasRole } = useAuth();
  return (
    <Link className="back" to={hasRole("learner") ? "/learn" : "/"}>
      <Icon name="back" size={18} />
      {t("lesson.back")}
    </Link>
  );
}

function LessonBody({ lesson, lang }: { lesson: Lesson; lang: string }) {
  const { t } = useTranslation();
  const { hasRole } = useAuth();
  const { blocks, source } = lesson;
  const p = `lesson-${lesson.id}`;
  return (
    <article lang={lang} className="stack-lg">
      <div className="stack">
        <BackLink />
        <span className="eyebrow">
          {lesson.module.title} / {lesson.topic.title}
        </span>
        <h1>
          <span className="mono faint">{lesson.id}</span> {lesson.title}
        </h1>
      </div>
      <p className="keypoint">{blocks.key_point}</p>
      <Section n={1} id={`${p}-explanation`} title={t("lesson.explanation")}>
        <p>{blocks.explanation}</p>
      </Section>
      <Section n={2} id={`${p}-steps`} title={t("lesson.steps")}>
        <ol>
          {blocks.steps.map((step, i) => (
            <li key={i}>{step}</li>
          ))}
        </ol>
      </Section>
      <Section n={3} id={`${p}-picture`} title={t("lesson.picture")}>
        <figure>
          <AuthImage path={pictureUrl(blocks.picture.path)} alt={blocks.picture.alt} className="quiz-picture" />
          <figcaption className="small muted">{blocks.picture.alt}</figcaption>
        </figure>
      </Section>
      <Section n={4} id={`${p}-common-mistake`} title={t("lesson.commonMistake")}>
        <p>{blocks.common_mistake}</p>
      </Section>
      <Section n={5} id={`${p}-remember`} title={t("lesson.remember")}>
        <p>{blocks.remember}</p>
      </Section>
      <footer className="stack" style={{ gap: "0.3rem" }}>
        <span className="eyebrow">{t("lesson.source")}</span>
        <p className="src-line">{t("lesson.sourceLine", { doc: source.doc, date: source.date, section: source.section })}</p>
        <p className="src-line">{t("lesson.version", { version: lesson.version })}</p>
      </footer>
      {hasRole("learner") && (
        <Link className="btn btn-primary btn-block" to={`/lessons/${encodeURIComponent(lesson.id)}/test`}>
          <span>{t("quiz.takeTest")}</span>
          <ArrowBox />
        </Link>
      )}
    </article>
  );
}
