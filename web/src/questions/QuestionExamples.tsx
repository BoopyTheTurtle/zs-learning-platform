import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import { Points } from "../moduletest/Feedback";
import type { GradeExample } from "./types";
import "../moduletest.css";

/**
 * The confirmed examples of a free-text question, for the content owner (PRN-08, #235). An
 * example is an instructor's decision on one answer; the AI grader sees up to five of them the
 * next time it grades the question. The owner reads them and removes a bad one, so it does not
 * spread. The list names the instructor and never the learner (SEC-19). It shows nothing while
 * the question has no example, and nothing when core refuses the list.
 */
export default function QuestionExamples({ questionId }: { questionId: string }) {
  const { t, i18n } = useTranslation();
  const { get, del } = useAuth();
  const lang = i18n.language === "en" ? "en" : "lv";
  const [examples, setExamples] = useState<GradeExample[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    get<GradeExample[]>(`/v1/questions/${encodeURIComponent(questionId)}/examples?lang=${lang}`)
      .then((list) => live && setExamples(list))
      .catch(() => live && setExamples([]));
    return () => {
      live = false;
    };
  }, [get, questionId, lang]);

  async function remove(example: GradeExample) {
    setBusy(example.id);
    setFailed(false);
    try {
      await del(`/v1/questions/${encodeURIComponent(questionId)}/examples/${encodeURIComponent(example.id)}`);
      setExamples((list) => list.filter((e) => e.id !== example.id));
    } catch {
      setFailed(true);
    }
    setBusy(null);
  }

  if (examples.length === 0) return null;
  return (
    <section className="qq-examples" aria-label={t("questions.examples.title")}>
      <h3 className="qq-sub">{t("questions.examples.title")}</h3>
      <p className="muted small">{t("questions.examples.intro")}</p>
      {failed && (
        <p role="alert" className="error">
          {t("questions.examples.deleteError")}
        </p>
      )}
      <ul className="qq-example-list">
        {examples.map((example) => (
          <li key={example.id} className="qq-example" data-example-id={example.id}>
            <q className="mt-free">{example.answer_text}</q>
            <Points points={example.points} />
            <p className="muted small">
              {t("questions.examples.by", {
                who: example.graded_by,
                when: new Date(example.created_at).toLocaleString(i18n.language),
              })}{" "}
              <span className="badge">{t(`questions.examples.class.${example.classification}`)}</span>
            </p>
            <div>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={busy !== null}
                onClick={() => void remove(example)}
              >
                {t("questions.examples.delete")}
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
