import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import type { Group } from "../auth/types";
import { useCoreGet } from "../auth/useCoreGet";
import { useCorePoll } from "../auth/useCorePoll";
import type { CourseProgress } from "../courses/types";
import GradeReturnPanel from "../dashboard/GradeReturnPanel";
import { GroupFloorControl, LearnerLevelControl } from "../dashboard/LevelControls";
import type { DashboardCourse, DashboardLearner, GroupDashboard, InstructorRecommendation, ModuleRef } from "../dashboard/types";
import { displayCode, localized } from "../ui/code";
import { Meter } from "../ui/marks";

/** NFR-12: a new answer shows within 10 seconds. Polling every 5 seconds leaves room for a slow call. */
export const DASHBOARD_POLL_MS = 5000;

function time(iso: string | null, language: string): string {
  return iso ? new Date(iso).toLocaleTimeString(language) : "";
}

/** A module leads to its course in the course administration, the page of it an instructor may open. */
function moduleLink(module: ModuleRef): string {
  return `/admin/courses/${encodeURIComponent(module.course_id)}`;
}

/**
 * The instructor's own recommendation (LRN-04, output 2): a flag per learner with weak topics,
 * never an action. It is separate from the learner's recommendation and the learner never sees it.
 * It loads again whenever the weak topics on the board change.
 */
function InstructorRecommendations({ learners, lang }: { learners: DashboardLearner[]; lang: "lv" | "en" }) {
  const { t } = useTranslation();
  const { get } = useAuth();
  const flagged = learners.filter((learner) => learner.weak_topics.length > 0);
  const signature = flagged.map((learner) => `${learner.id}:${learner.weak_topics.join(",")}`).join("|");
  const [items, setItems] = useState<InstructorRecommendation[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    Promise.all(
      flagged.map((learner) =>
        get<InstructorRecommendation>(`/v1/learners/${encodeURIComponent(learner.id)}/recommendations?lang=${lang}`),
      ),
    )
      .then((result) => live && (setItems(result), setFailed(false)))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
    // `signature` stands for `flagged`: reload only when the weak topics change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [get, lang, signature]);

  return (
    <section className="panel" aria-labelledby="inst-rec-title">
      <h2 id="inst-rec-title">{t("dashboard.recTitle")}</h2>
      <p className="small muted">{t("dashboard.flagsNote")}</p>
      {failed && <p role="alert">{t("errors.generic")}</p>}
      {flagged.length === 0 && <p className="muted">{t("dashboard.noFlags")}</p>}
      {flagged.length > 0 && items === null && !failed && <p className="muted">{t("common.loading")}</p>}
      {items && items.length > 0 && (
        <ul className="plain-list">
          {items.map((rec) => (
            <li key={rec.learner_id}>
              <strong className="mono">{displayCode(rec.learner_id)}</strong>
              {rec.flags.length === 0 && <span className="muted">{t("dashboard.noFlags")}</span>}
              {rec.flags.map((flag) => (
                <span key={flag.topic}>
                  {flag.title}{" "}
                  <span className="muted">{t("dashboard.flagLine", { misses: flag.misses, answers: flag.answers })}</span>
                  {flag.critical_misses > 0 && (
                    <>
                      {" "}
                      <span className="badge badge-crit">{t("dashboard.criticalMisses", { count: flag.critical_misses })}</span>
                    </>
                  )}
                  <span className="small muted block">
                    {t("dashboard.modules", { list: flag.modules.map((module) => module.title).join(", ") })}
                  </span>
                </span>
              ))}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** One learner's progress in one course of the group: modules completed and, where the course has one, the final test. */
function CourseLine({ course, progress, lang }: { course: DashboardCourse; progress: CourseProgress | undefined; lang: "lv" | "en" }) {
  const { t } = useTranslation();
  const line = t("dashboard.courseLine", {
    title: localized(course.title, lang),
    completed: progress?.modules_completed ?? 0,
    total: progress?.modules_total ?? course.modules_total,
  });
  const finalTest = course.has_final_test && progress?.final_test ? ` · ${t(`dashboard.finalTest.${progress.final_test.state}`)}` : "";
  return <span className="small block">{line + finalTest}</span>;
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
    <div className="desk-body">
      <p className={failing ? "notice warn" : "muted small"} aria-live="polite">
        {failing ? t("dashboard.stale") : t("dashboard.updated", { time: time(board.generated_at, i18n.language) })}
      </p>

      <div className="kpis">
        <div className="kpi">
          <span className="small muted">{t("dashboard.kpiLearners")}</span>
          <span className="value">{board.summary.learners}</span>
        </div>
        <div className="kpi">
          <span className="small muted">{t("dashboard.kpiAnswers")}</span>
          <span className="value">{board.summary.answers}</span>
        </div>
        <div className="kpi">
          <span className="small muted">{t("dashboard.kpiMisses")}</span>
          <span className="value">{board.summary.misses}</span>
        </div>
      </div>

      <div className="two-col">
        <section className="panel" aria-labelledby="most-missed-title">
          <h2 id="most-missed-title">{t("dashboard.mostMissed")}</h2>
          {board.most_missed.length === 0 ? (
            <p className="muted">{t("dashboard.noMisses")}</p>
          ) : (
            <ol className="plain-list">
              {board.most_missed.map((q) => (
                <li key={q.question_id}>
                  <div className="row-between wrap">
                    <strong>
                      <Link to={`/question-stats?course=${q.module.course_id}&question=${q.question_id}`}>{q.text}</Link>
                    </strong>
                    <span className={`badge ${q.miss_rate_percent >= 50 ? "badge-crit" : "badge-warn"}`}>
                      {t("dashboard.missRate", { percent: q.miss_rate_percent })}
                    </span>
                  </div>
                  <Meter value={q.miss_rate_percent} crit={q.miss_rate_percent >= 50} label={t("dashboard.missRate", { percent: q.miss_rate_percent })} />
                  <span className="small muted">
                    {t("dashboard.missedOf", { misses: q.misses, answers: q.answers })} ·{" "}
                    <Link to={moduleLink(q.module)}>{t("dashboard.module", { title: q.module.title })}</Link>
                    {q.critical && (
                      <>
                        {" "}
                        <span className="badge badge-crit">{t("quiz.critical")}</span>
                      </>
                    )}
                  </span>
                </li>
              ))}
            </ol>
          )}
        </section>

        <InstructorRecommendations learners={board.learners} lang={lang} />
      </div>

      <section className="panel" aria-labelledby="weak-topics-title">
        <h2 id="weak-topics-title">{t("dashboard.weakTopics")}</h2>
        {board.weak_topics.length === 0 ? (
          <p className="muted">{t("dashboard.noWeakTopics")}</p>
        ) : (
          <ul className="plain-list">
            {board.weak_topics.map((topic) => (
              <li key={topic.topic}>
                <strong>{topic.title}</strong>
                <span className="small muted">
                  {t("dashboard.weakLearners", { count: topic.learners })} ·{" "}
                  {t("dashboard.flagLine", { misses: topic.misses, answers: topic.answers })}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {board.courses.length > 0 && (
        <section className="panel" aria-labelledby="practice-level-title">
          <h2 id="practice-level-title">{t("dashboard.level.title")}</h2>
          <p className="small muted">{t("dashboard.level.note")}</p>
          <ul className="plain-list">
            {board.courses.map((course) => (
              <GroupFloorControl key={course.id} groupId={groupId} course={course} lang={lang} />
            ))}
          </ul>
        </section>
      )}

      <section className="stack" aria-labelledby="learners-title">
        <h2 id="learners-title">{t("dashboard.learners")}</h2>
        {board.learners.length === 0 ? (
          <p className="muted">{t("dashboard.noLearners")}</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t("dashboard.colLearner")}</th>
                  <th>{t("dashboard.colModules")}</th>
                  <th>{t("dashboard.colCourses")}</th>
                  <th>{t("dashboard.colAnswers")}</th>
                  <th>{t("dashboard.colWeak")}</th>
                  <th>{t("dashboard.colLast")}</th>
                </tr>
              </thead>
              <tbody>
                {board.learners.map((learner) => (
                  <tr key={learner.id} className={learner.weak_topics.length > 0 ? "row-flag" : undefined}>
                    <td className="mono nowrap">{displayCode(learner.id)}</td>
                    <td className="nowrap">
                      {t("dashboard.modulesOf", { completed: learner.modules_completed, total: learner.modules_total })}
                    </td>
                    <td>
                      {board.courses.map((course) => (
                        <span key={course.id} className="block">
                          <CourseLine course={course} progress={learner.courses.find((p) => p.course_id === course.id)} lang={lang} />
                          <LearnerLevelControl learnerId={learner.id} course={course} lang={lang} />
                        </span>
                      ))}
                    </td>
                    <td className="nowrap">{t("dashboard.answersOf", { misses: learner.misses, answers: learner.answers })}</td>
                    <td>{learner.weak_topics.length > 0 ? learner.weak_topics.join(", ") : "–"}</td>
                    <td className="nowrap">{time(learner.last_answer_at, i18n.language) || "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

/** Live view of one group for its instructor (ANA-07, NFR-12). Pseudonymous codes only. */
export default function DashboardPage() {
  const { t } = useTranslation();
  const groups = useCoreGet<Group[]>("/v1/groups");
  const [chosen, setChosen] = useState<string | null>(null);
  const mine = groups.state === "ready" ? groups.data.filter((g) => g.member_role === "instructor") : [];
  const selected = chosen && mine.some((g) => g.id === chosen) ? chosen : (mine[0]?.id ?? null);

  return (
    <>
      <div className="desk-head">
        <h1>{t("dashboard.title")}</h1>
        {mine.length > 1 && (
          <label>
            <span className="visually-hidden">{t("dashboard.group")}</span>
            <select value={selected ?? ""} onChange={(event) => setChosen(event.target.value)}>
              {mine.map((group) => (
                <option key={group.id} value={group.id}>
                  {group.label}
                </option>
              ))}
            </select>
          </label>
        )}
        {mine.length === 1 && <span className="badge">{mine[0].label}</span>}
      </div>
      {groups.state === "loading" && <p className="muted">{t("common.loading")}</p>}
      {groups.state === "error" && <p role="alert">{t("errors.generic")}</p>}
      {groups.state === "ready" && mine.length === 0 && <p className="muted">{t("groups.none")}</p>}
      {selected && <Board key={selected} groupId={selected} />}
      {selected && <GradeReturnPanel key={`grades-${selected}`} groupId={selected} />}
    </>
  );
}
