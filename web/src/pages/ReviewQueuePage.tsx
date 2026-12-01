import { useCallback, useEffect, useId, useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import PageViewer from "../knowledge/PageViewer";
import { Points } from "../moduletest/Feedback";
import { COMMENT_MAX } from "../reviews/types";
import type { ReviewItem } from "../reviews/types";
import { localized } from "../ui/code";
import "../moduletest.css";
import "../reviews.css";

type Lang = "lv" | "en";
type State = "open" | "resolved";

/**
 * The instructor's grade (LRN-13, LRN-14): a plain right or wrong, or, for a written answer with
 * several expected points, a judgement per point. The boxes start from what the current grade
 * judged, so the instructor changes only what the AI got wrong.
 */
function GradeForm({ item, lang, onGraded }: { item: ReviewItem; lang: Lang; onGraded: () => void }) {
  const { t } = useTranslation();
  const { post } = useAuth();
  const expected = item.question.type === "free_text" ? item.question.expected_points ?? [] : [];
  const perPoint = expected.length > 1;
  const [covered, setCovered] = useState<boolean[]>(() =>
    expected.map((_, i) => item.grade?.points?.[i]?.covered ?? false),
  );
  // The decision teaches the grader only where the AI graded the answer or left it pending.
  const teaches =
    item.question.type === "free_text" &&
    (item.grade_history.some((g) => g.evaluated_by === "ai") ||
      item.review.reason === "ai_off" ||
      item.review.reason === "ai_unverified");
  const [reuse, setReuse] = useState(true);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const id = useId();

  async function grade(event: FormEvent, decision: { verdict: "correct" | "incorrect" } | { points: boolean[] }) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await post(`/v1/answers/${item.answer_id}/grades`, {
        ...decision,
        ...(teaches && !reuse ? { reuse: false } : {}),
        ...(comment.trim() ? { comment: comment.trim() } : {}),
      });
      onGraded();
    } catch (failure) {
      // Another instructor of the group may have graded it first: the list refreshes either way.
      if (failure instanceof ApiError && failure.status === 404) onGraded();
      else setError(t("reviews.queue.gradeError"));
      setBusy(false);
    }
  }

  return (
    <form className="review-form" onSubmit={(event) => event.preventDefault()} noValidate>
      {perPoint && (
        <fieldset className="review-points">
          <legend>{t("reviews.queue.perPoint")}</legend>
          {expected.map((point, i) => (
            <label key={i} className="review-point">
              <input
                type="checkbox"
                checked={covered[i]}
                disabled={busy}
                onChange={(event) => setCovered((list) => list.map((c, j) => (j === i ? event.target.checked : c)))}
              />
              <span>{localized(point, lang)}</span>
            </label>
          ))}
          <div>
            <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={(e) => grade(e, { points: covered })}>
              {t("reviews.queue.savePoints")}
            </button>
          </div>
        </fieldset>
      )}
      <label>
        <span>{t("reviews.queue.comment")}</span>
        <textarea
          value={comment}
          maxLength={COMMENT_MAX}
          rows={2}
          aria-describedby={error ? id : undefined}
          onChange={(event) => setComment(event.target.value)}
        />
      </label>
      {teaches && (
        <label className="review-point">
          <input type="checkbox" checked={reuse} disabled={busy} onChange={(event) => setReuse(event.target.checked)} />
          <span>{t("reviews.queue.reuse")}</span>
        </label>
      )}
      {error && (
        <p id={id} role="alert" className="error">
          {error}
        </p>
      )}
      <div className="row wrap">
        <button
          type="button"
          className={perPoint ? "btn btn-secondary btn-sm" : "btn btn-primary btn-sm"}
          disabled={busy}
          onClick={(e) => grade(e, { verdict: "correct" })}
        >
          {t("reviews.queue.markCorrect")}
        </button>
        <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={(e) => grade(e, { verdict: "incorrect" })}>
          {t("reviews.queue.markIncorrect")}
        </button>
      </div>
    </form>
  );
}

/**
 * The instructor's queue of answers that wait for a human grade (LRN-14, PRN-08). It holds answers
 * a learner asked to have reviewed, free-text answers the question leaves to a human, and answers
 * the AI could not grade. Each item shows the answer, the AI's reason and quote when there is
 * one, and the source page; the instructor confirms or overrides. The earlier grade stays in the
 * history. Learners appear by pseudonymous ID only (SEC-18), and an instructor sees only their own
 * groups (SEC-19).
 */
export default function ReviewQueuePage() {
  const { t, i18n } = useTranslation();
  const lang: Lang = i18n.language === "en" ? "en" : "lv";
  const { get } = useAuth();
  const [state, setState] = useState<State>("open");
  const [items, setItems] = useState<ReviewItem[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [reload, setReload] = useState(0);
  const [viewing, setViewing] = useState<{ answerId: string; version: string; page: number } | null>(null);

  useEffect(() => {
    let live = true;
    setFailed(false);
    get<ReviewItem[]>(`/v1/review-queue?state=${state}`)
      .then((list) => live && setItems(list))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [get, state, reload]);

  const refresh = useCallback(() => {
    setViewing(null);
    setReload((n) => n + 1);
  }, []);
  const change = useCallback((page: number) => setViewing((v) => v && { ...v, page }), []);

  return (
    <>
      <h1>{t("reviews.queue.title")}</h1>
      <p className="muted">{t("reviews.queue.intro")}</p>

      <div className="reviews-head">
        <div className="seg" role="group" aria-label={t("reviews.queue.filter")}>
          {(["open", "resolved"] as const).map((value) => (
            <button
              key={value}
              type="button"
              aria-pressed={state === value}
              onClick={() => {
                setItems(null);
                setState(value);
              }}
            >
              {t(`reviews.queue.${value}`)}
            </button>
          ))}
        </div>
        {items && <span className="muted small" aria-live="polite">{t("reviews.queue.count", { count: items.length })}</span>}
      </div>

      {failed && (
        <p role="alert" className="error">
          {t("errors.generic")}
        </p>
      )}
      {!failed && items === null && <p className="muted">{t("common.loading")}</p>}
      {items && items.length === 0 && (
        <p className="panel-quiet">{t(state === "open" ? "reviews.queue.emptyOpen" : "reviews.queue.emptyResolved")}</p>
      )}

      <ul className="review-list">
        {(items ?? []).map((item) => {
          const grade = item.grade;
          const isViewing = viewing?.answerId === item.answer_id;
          return (
            <li key={item.answer_id} className="panel review-item" data-answer-id={item.answer_id}>
              <div className="review-meta">
                <strong>{localized(item.module.title, lang)}</strong>
                <span className="muted small">{localized(item.course.title, lang)}</span>
                <span className="muted small">{t("reviews.queue.learner", { id: item.learner_id })}</span>
                <span className="faint small">{new Date(item.requested_at).toLocaleString(i18n.language)}</span>
                <span className="badge">{t(`reviews.queue.reason.${item.review.reason ?? "grader_human"}`)}</span>
              </div>
              <p className="review-question">{localized(item.question.text, lang)}</p>
              <div className="review-answer">
                <span className="muted">{t("reviews.queue.answer")}</span>
                <q>{item.answer.text || t("moduleTest.noAnswer")}</q>
              </div>
              {item.review.note && (
                <div className="review-answer review-note">
                  <span className="muted">{t("reviews.queue.note")}</span>
                  <q>{item.review.note}</q>
                </div>
              )}
              {item.question.expected_points && item.question.expected_points.length > 0 && (
                <div>
                  <span className="muted">{t("reviews.queue.expected")}</span>
                  <ul>
                    {item.question.expected_points.map((point, i) => (
                      <li key={i}>{localized(point, lang)}</li>
                    ))}
                  </ul>
                </div>
              )}
              {grade ? (
                <div className="notice">
                  <p>
                    <span className="badge">
                      {grade.evaluated_by === "ai" ? t("moduleTest.aiEvaluated") : t("reviews.queue.byInstructor")}
                    </span>{" "}
                    <strong>{t(`reviews.queue.verdict.${grade.verdict}`)}</strong>
                    {typeof grade.score === "number" && grade.score > 0 && grade.score < 1 && (
                      <> {t("reviews.queue.score", { percent: Math.round(grade.score * 100) })}</>
                    )}
                  </p>
                  {grade.reason && <p>{grade.reason}</p>}
                  <Points points={grade.points} />
                  {grade.quote && (
                    <p>
                      <q>{grade.quote}</q>
                      {grade.source_page ? ` (${t("reviews.queue.page", { page: grade.source_page })})` : ""}
                    </p>
                  )}
                  {grade.comment && <p className="muted">{grade.comment}</p>}
                </div>
              ) : (
                <p className="notice">{t("reviews.queue.noGrade")}</p>
              )}
              {item.grade_history.length > 1 && (
                <p className="muted small">
                  {t("reviews.queue.history", { count: item.grade_history.length - 1 })}
                </p>
              )}
              <p>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  aria-expanded={isViewing}
                  onClick={() =>
                    setViewing(
                      isViewing
                        ? null
                        : { answerId: item.answer_id, version: item.question.source.version_id, page: item.question.source.page },
                    )
                  }
                >
                  {isViewing ? t("moduleTest.hideSource") : t("moduleTest.showSource", { page: item.question.source.page })}
                </button>
              </p>
              {isViewing && viewing && (
                <PageViewer
                  versionId={viewing.version}
                  page={viewing.page}
                  onPageChange={change}
                  onClose={() => setViewing(null)}
                />
              )}
              {state === "open" || item.review.state !== "resolved" ? (
                <GradeForm item={item} lang={lang} onGraded={refresh} />
              ) : (
                <p className="muted small">{t("reviews.queue.resolvedAt", { when: new Date(item.resolved_at ?? "").toLocaleString(i18n.language) })}</p>
              )}
            </li>
          );
        })}
      </ul>
    </>
  );
}
