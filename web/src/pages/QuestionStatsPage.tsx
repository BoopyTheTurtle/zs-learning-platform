import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import type { Course, CourseSummary } from "../courses/types";
import type { Question } from "../questions/types";
import type { QuestionStats, QuestionVersionStats, StatsSort } from "../questionstats/types";
import type { ProblemReport } from "../reports/types";
import { localized } from "../ui/code";
import "../questionstats.css";

type Lang = "lv" | "en";
const SORTS: StatsSort[] = ["miss_rate", "answers", "open_reports", "override_rate"];

function percent(value: number | null, none: string): string {
  return value === null ? none : `${value}%`;
}

function VersionBlock({ stats, current }: { stats: QuestionVersionStats; current: boolean }) {
  const { t } = useTranslation();
  const none = t("qstats.none");
  return (
    <section className="panel" aria-label={t("qstats.version", { n: stats.version })}>
      <h3>
        {t("qstats.version", { n: stats.version })}
        {current && <span className="faint small"> · {t("qstats.current")}</span>}
      </h3>
      <p>
        {t("qstats.answers")}: {stats.answers} · {t("qstats.missRate")}: {percent(stats.miss_rate_percent, none)}
        {stats.awaiting_grade > 0 && <> · {t("qstats.awaiting", { count: stats.awaiting_grade })}</>}
      </p>
      <p className="small muted">
        {stats.ai_grades === 0
          ? t("qstats.aiNone")
          : t("qstats.aiLine", {
              overrides: stats.ai_overrides,
              grades: stats.ai_grades,
              percent: stats.override_rate_percent ?? 0,
            })}
      </p>
      {stats.options.length > 0 && (
        <ul className="qs-options" aria-label={t("qstats.options")}>
          {stats.options.map((o) => (
            <li key={o.option_id}>
              <strong>{o.option_id}</strong>
              {o.correct && <span className="badge"> {t("qstats.correctOption")}</span>}{" "}
              {t("qstats.chosen", { chosen: o.chosen, share: o.share_percent ?? 0 })}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Detail({ stats, reports }: { stats: QuestionStats; reports: ProblemReport[] }) {
  const { t, i18n } = useTranslation();
  return (
    <div className="qs-detail" aria-live="polite">
      {stats.versions.map((v) => (
        <VersionBlock key={v.version} stats={v} current={v.version === stats.current_version} />
      ))}
      <section className="panel" aria-label={t("qstats.openReports")}>
        <h3>{t("qstats.openReports")}</h3>
        {reports.length === 0 ? (
          <p className="muted">{t("qstats.noReports")}</p>
        ) : (
          <ul className="plain-list">
            {reports.map((r) => (
              <li key={r.id}>
                <p className="report-note">{r.note}</p>
                <span className="small muted">
                  {t("qstats.by", { role: t(`qstats.role.${r.reporter_role}`) })} ·{" "}
                  {new Date(r.created_at).toLocaleString(i18n.language)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

/**
 * Each question's numbers (ANA-02, ANA-03): answers, miss rate, the share of each option, AI grades
 * and the instructor overrides of them, and open reports. A content owner reads any course, an
 * instructor the courses they built. The numbers hold no learner (SEC-19). The dashboard's
 * most-missed list links here with ?course= and ?question=.
 */
export default function QuestionStatsPage() {
  const { t, i18n } = useTranslation();
  const lang: Lang = i18n.language === "en" ? "en" : "lv";
  const { get } = useAuth();
  const initial = new URLSearchParams(window.location.search);
  const [catalog, setCatalog] = useState<CourseSummary[]>([]);
  const [courseId, setCourseId] = useState(initial.get("course") ?? "");
  const [moduleId, setModuleId] = useState("");
  const [sort, setSort] = useState<StatsSort>("miss_rate");
  const [minAnswers, setMinAnswers] = useState(0);
  const [reload, setReload] = useState(0);
  const [course, setCourse] = useState<Course | null>(null);
  const [texts, setTexts] = useState<Record<string, Question>>({});
  const [rows, setRows] = useState<QuestionStats[] | null>(null);
  const [reports, setReports] = useState<ProblemReport[]>([]);
  const [failed, setFailed] = useState<"none" | "access" | "error">("none");
  const [selectedId, setSelectedId] = useState<string | null>(initial.get("question"));

  useEffect(() => {
    get<CourseSummary[]>("/v1/catalog/courses")
      .then(setCatalog)
      .catch(() => undefined); // the filter then offers no course
  }, [get]);

  useEffect(() => {
    if (!courseId) {
      setCourse(null);
      return;
    }
    let live = true;
    get<Course>(`/v1/courses/${courseId}`)
      .then(async (found) => {
        const lists = await Promise.all(
          found.modules.map((m) => get<Question[]>(`/v1/modules/${m.id}/questions`).catch(() => [] as Question[])),
        );
        if (!live) return;
        setCourse(found);
        setTexts(Object.fromEntries(lists.flat().map((q) => [q.id, q])));
      })
      .catch(() => live && setCourse(null)); // rows then show a plain "Question"
    return () => {
      live = false;
    };
  }, [get, courseId]);

  useEffect(() => {
    if (!courseId) {
      setRows(null);
      return;
    }
    let live = true;
    setFailed("none");
    const query = new URLSearchParams({ sort, min_answers: String(minAnswers) });
    if (moduleId) query.set("module_id", moduleId);
    get<QuestionStats[]>(`/v1/courses/${courseId}/question-stats?${query}`)
      .then((list) => live && setRows(list))
      .catch((failure) => {
        if (!live) return;
        setRows(null);
        setFailed(failure instanceof ApiError && failure.status === 404 ? "access" : "error");
      });
    get<ProblemReport[]>(`/v1/problem-reports?status=open&course_id=${courseId}`)
      .then((list) => live && setReports(list))
      .catch(() => live && setReports([]));
    return () => {
      live = false;
    };
  }, [get, courseId, moduleId, sort, minAnswers, reload]);

  const selected = rows?.find((r) => r.question_id === selectedId) ?? null;
  const selectedReports = useMemo(
    () => reports.filter((r) => r.target.question_id === selectedId),
    [reports, selectedId],
  );
  const none = t("qstats.none");

  function label(id: string): string {
    const q = texts[id];
    return q ? ((lang === "en" ? q.text.en : q.text.lv) || q.text.lv) : t("qstats.unknownQuestion");
  }

  return (
    <>
      <h1>{t("qstats.title")}</h1>
      <p className="muted">{t("qstats.intro")}</p>

      <div className="qs-filters">
        <label>
          <span>{t("qstats.course")}</span>
          <select
            value={courseId}
            onChange={(e) => {
              setRows(null);
              setCourseId(e.target.value);
              setModuleId("");
              setSelectedId(null);
            }}
          >
            <option value="">{t("qstats.pickCourse")}</option>
            {catalog.map((c) => (
              <option key={c.id} value={c.id}>
                {localized(c.title, lang)}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>{t("qstats.module")}</span>
          <select value={moduleId} disabled={!course} onChange={(e) => setModuleId(e.target.value)}>
            <option value="">{t("qstats.allModules")}</option>
            {(course?.modules ?? []).map((m) => (
              <option key={m.id} value={m.id}>
                {m.position}. {localized(m.title, lang)}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>{t("qstats.sort")}</span>
          <select value={sort} onChange={(e) => setSort(e.target.value as StatsSort)}>
            {SORTS.map((s) => (
              <option key={s} value={s}>
                {t(`qstats.sorts.${s}`)}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>{t("qstats.minAnswers")}</span>
          <input
            type="number"
            min={0}
            value={minAnswers}
            onChange={(e) => setMinAnswers(Math.max(0, Number(e.target.value) || 0))}
          />
        </label>
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => setReload((n) => n + 1)}>
          {t("qstats.refresh")}
        </button>
      </div>

      {failed === "access" && (
        <p role="alert" className="error">
          {t("qstats.noAccess")}
        </p>
      )}
      {failed === "error" && (
        <p role="alert" className="error">
          {t("errors.generic")}
        </p>
      )}
      {courseId && failed === "none" && rows === null && <p className="muted">{t("common.loading")}</p>}
      {rows && rows.length === 0 && <p className="panel-quiet">{t("qstats.empty")}</p>}

      {rows && rows.length > 0 && (
        <table className="qs-table">
          <thead>
            <tr>
              <th scope="col">{t("qstats.question")}</th>
              <th scope="col" className="num">{t("qstats.answers")}</th>
              <th scope="col" className="num">{t("qstats.missRate")}</th>
              <th scope="col" className="num">{t("qstats.reports")}</th>
              <th scope="col" className="num">{t("qstats.overrides")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.question_id} className={r.question_id === selectedId ? "selected" : undefined}>
                <th scope="row">
                  <button
                    type="button"
                    className="btn btn-link"
                    aria-current={r.question_id === selectedId ? "true" : undefined}
                    onClick={() => setSelectedId(r.question_id)}
                  >
                    {label(r.question_id)}
                  </button>
                </th>
                <td className="num">{r.totals.answers}</td>
                <td className="num">{percent(r.totals.miss_rate_percent, none)}</td>
                <td className="num">{r.totals.open_reports}</td>
                <td className="num">{percent(r.totals.override_rate_percent, none)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {selected && <Detail stats={selected} reports={selectedReports} />}
    </>
  );
}
