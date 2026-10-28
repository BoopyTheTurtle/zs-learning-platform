import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import type { Group } from "../auth/types";
import { useCoreGet } from "../auth/useCoreGet";
import { useCorePoll } from "../auth/useCorePoll";
import type { DashboardLearner, GroupDashboard, InstructorRecommendation } from "../dashboard/types";
import "../quiz.css";

/** NFR-12: a new answer shows within 10 seconds. Polling every 5 seconds leaves room for a slow call. */
export const DASHBOARD_POLL_MS = 5000;

function time(iso: string | null, language: string): string {
  return iso ? new Date(iso).toLocaleTimeString(language) : "";
}

/** The instructor's own recommendation about one learner (LRN-04): a flag, never an action. */
function Flags({ learnerId, lang }: { learnerId: string; lang: "lv" | "en" }) {
  const { t } = useTranslation();
  const rec = useCoreGet<InstructorRecommendation>(
    `/v1/learners/${encodeURIComponent(learnerId)}/recommendations?lang=${lang}`,
  );
  if (rec.state === "loading") return <p className="muted">{t("common.loading")}</p>;
  if (rec.state === "error") return <p role="alert">{t("errors.generic")}</p>;
  if (rec.data.flags.length === 0) return <p className="muted">{t("dashboard.noFlags")}</p>;
  return (
    <>
      <p className="muted">{t("dashboard.flagsNote")}</p>
      <ul className="dash-flags">
        {rec.data.flags.map((flag) => (
          <li key={flag.topic}>
            <strong>{flag.topic}</strong> {t("dashboard.flagLine", { misses: flag.misses, answers: flag.answers })}
            {flag.critical_misses > 0 && (
              <span className="tag">{t("dashboard.criticalMisses", { count: flag.critical_misses })}</span>
            )}
            <div className="muted">
              {t("dashboard.lessons")}: {flag.lessons.map((lesson) => `${lesson.id} ${lesson.title}`).join(", ")}
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

function LearnerRow({ learner, lang, language }: { learner: DashboardLearner; lang: "lv" | "en"; language: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <>
      <tr>
        <td>
          <code>{learner.id}</code>
        </td>
        <td>{t("dashboard.lessonsOf", { passed: learner.lessons_passed, total: learner.lessons_total })}</td>
        <td>{t("dashboard.answersOf", { misses: learner.misses, answers: learner.answers })}</td>
        <td>{learner.weak_topics.length > 0 ? learner.weak_topics.join(", ") : "–"}</td>
        <td>{time(learner.last_answer_at, language) || "–"}</td>
        <td>
          <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? t("dashboard.hideFlags") : t("dashboard.showFlags")}
          </button>
        </td>
      </tr>
      {open && (
        <tr>
          <td colSpan={6}>
            <Flags learnerId={learner.id} lang={lang} />
          </td>
        </tr>
      )}
    </>
  );
}

function Board({ groupId }: { groupId: string }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const { result, failing } = useCorePoll<GroupDashboard>(
    `/v1/groups/${encodeURIComponent(groupId)}/dashboard?lang=${lang}`,
    DASHBOARD_POLL_MS,
  );
  if (result.state === "loading") return <p className="muted">{t("common.loading")}</p>;
  if (result.state === "error") return <p role="alert">{t("errors.generic")}</p>;
  const board = result.data;
  return (
    <>
      <p className="muted" aria-live="polite">
        {failing ? t("dashboard.stale") : t("dashboard.updated", { time: time(board.generated_at, i18n.language) })}
        {" · "}
        {t("dashboard.summary", {
          learners: board.summary.learners,
          answers: board.summary.answers,
          misses: board.summary.misses,
        })}
      </p>

      <h2>{t("dashboard.mostMissed")}</h2>
      {board.most_missed.length === 0 ? (
        <p className="muted">{t("dashboard.noMisses")}</p>
      ) : (
        <ol className="cards">
          {board.most_missed.map((q) => (
            <li key={q.question_id}>
              <div className="card-head">
                <strong>{q.text}</strong>
                <span className="tag">{t("dashboard.missRate", { percent: q.miss_rate_percent })}</span>
              </div>
              <p className="muted">
                {t("dashboard.missedOf", { misses: q.misses, answers: q.answers })} ·{" "}
                <Link to={`/lessons/${encodeURIComponent(q.lesson_id)}`}>{t("dashboard.lesson", { id: q.lesson_id })}</Link>
                {q.critical && <span className="tag">{t("quiz.critical")}</span>}
              </p>
            </li>
          ))}
        </ol>
      )}

      <h2>{t("dashboard.learners")}</h2>
      {board.learners.length === 0 ? (
        <p className="muted">{t("groups.noLearners")}</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t("dashboard.colLearner")}</th>
                <th>{t("dashboard.colLessons")}</th>
                <th>{t("dashboard.colAnswers")}</th>
                <th>{t("dashboard.colWeak")}</th>
                <th>{t("dashboard.colLast")}</th>
                <th>
                  <span className="visually-hidden">{t("dashboard.colFlags")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {board.learners.map((learner) => (
                <LearnerRow key={learner.id} learner={learner} lang={lang} language={i18n.language} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

/** Live view of one group for its instructor (ANA-07, NFR-12). Pseudonymous IDs only. */
export default function DashboardPage() {
  const { t } = useTranslation();
  const { hasRole } = useAuth();
  const groups = useCoreGet<Group[]>("/v1/groups");
  const [chosen, setChosen] = useState<string | null>(null);
  const admin = hasRole("admin");
  const mine = groups.state === "ready" ? groups.data.filter((g) => admin || g.member_role === "instructor") : [];
  const selected = chosen && mine.some((g) => g.id === chosen) ? chosen : (mine[0]?.id ?? null);

  return (
    <div className="quiz">
      <h1>{t("dashboard.title")}</h1>
      {groups.state === "loading" && <p className="muted">{t("common.loading")}</p>}
      {groups.state === "error" && <p role="alert">{t("errors.generic")}</p>}
      {groups.state === "ready" && mine.length === 0 && <p className="muted">{t("groups.none")}</p>}
      {mine.length > 1 && (
        <label>
          {t("dashboard.group")}{" "}
          <select value={selected ?? ""} onChange={(event) => setChosen(event.target.value)}>
            {mine.map((group) => (
              <option key={group.id} value={group.id}>
                {group.label}
              </option>
            ))}
          </select>
        </label>
      )}
      {selected && <Board key={selected} groupId={selected} />}
    </div>
  );
}
