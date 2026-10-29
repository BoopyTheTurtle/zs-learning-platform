import { useCallback, useEffect, useId, useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import { NOTE_MAX } from "../reports/types";
import type { ProblemReport } from "../reports/types";
import { localized } from "../ui/code";
import "../reports.css";

type Lang = "lv" | "en";
type Status = "open" | "closed";

interface CourseInfo {
  title: { lv: string; en: string };
  modules: { id: string; position: number; title: { lv: string; en: string } }[];
}

/** Where the reported item lives: the slide in the module view, or the module's test. */
function targetLink(report: ProblemReport): string {
  return report.target.type === "module_page"
    ? `/modules/${report.module_id}?p=${report.target.page}`
    : `/modules/${report.module_id}/test`;
}

function CloseForm({ report, onClosed }: { report: ProblemReport; onClosed: () => void }) {
  const { t } = useTranslation();
  const { post } = useAuth();
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const id = useId();

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!note.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      await post<ProblemReport>(`/v1/problem-reports/${report.id}/close`, { owner_note: note.trim() });
      onClosed();
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 409) onClosed();
      else setError(t("reports.queue.closeError"));
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <div>
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => setOpen(true)}>
          {t("reports.queue.closeOpen")}
        </button>
      </div>
    );
  }
  return (
    <form className="report-close" onSubmit={submit} noValidate>
      <label>
        <span>{t("reports.queue.ownerNote")}</span>
        <textarea
          value={note}
          maxLength={NOTE_MAX}
          required
          autoFocus
          rows={3}
          aria-describedby={error ? id : undefined}
          onChange={(event) => setNote(event.target.value)}
        />
      </label>
      {error && (
        <p id={id} role="alert" className="error">
          {error}
        </p>
      )}
      <div className="row wrap">
        <button type="submit" className="btn btn-primary btn-sm" disabled={!note.trim() || busy}>
          {t("reports.queue.closeSubmit")}
        </button>
        <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => setOpen(false)}>
          {t("reports.cancel")}
        </button>
      </div>
    </form>
  );
}

/**
 * The content owner's queue of problem reports, per module (LRN-15). Each report shows its note
 * and where it points; the owner closes it with a note. A report does not pull the item: only
 * unpublishing the course or withdrawing the question does. A report names the reporter's role and
 * nothing else (SEC-19).
 */
export default function ReportsPage() {
  const { t, i18n } = useTranslation();
  const lang: Lang = i18n.language === "en" ? "en" : "lv";
  const { get } = useAuth();
  const [status, setStatus] = useState<Status>("open");
  const [reports, setReports] = useState<ProblemReport[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [courses, setCourses] = useState<Record<string, CourseInfo>>({});
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let live = true;
    setFailed(false);
    get<ProblemReport[]>(`/v1/problem-reports?status=${status}`)
      .then((list) => live && setReports(list))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [get, status, reload]);

  const wanted = reports ? [...new Set(reports.map((r) => r.course_id))].filter((id) => !courses[id]) : [];
  useEffect(() => {
    for (const id of wanted) {
      get<CourseInfo>(`/v1/courses/${id}`)
        .then((course) => setCourses((known) => ({ ...known, [id]: course })))
        .catch(() => undefined); // the heading falls back to a plain "Module"
    }
  }, [get, wanted.join(",")]);

  const refresh = useCallback(() => setReload((n) => n + 1), []);

  const groups = new Map<string, ProblemReport[]>();
  for (const report of reports ?? []) groups.set(report.module_id, [...(groups.get(report.module_id) ?? []), report]);

  function heading(moduleId: string, courseId: string): string {
    const course = courses[courseId];
    const module = course?.modules.find((m) => m.id === moduleId);
    if (!course || !module) return t("reports.queue.moduleFallback");
    return `${localized(course.title, lang)} · ${t("reports.queue.module", { n: module.position, title: localized(module.title, lang) })}`;
  }

  return (
    <>
      <h1>{t("reports.queue.title")}</h1>
      <p className="muted">{t("reports.queue.intro")}</p>

      <div className="reports-head">
        <div className="seg" role="group" aria-label={t("reports.queue.filter")}>
          {(["open", "closed"] as const).map((value) => (
            <button key={value} type="button" aria-pressed={status === value} onClick={() => {
                setReports(null);
                setStatus(value);
              }}>
              {t(`reports.queue.${value}`)}
            </button>
          ))}
        </div>
        {reports && <span className="muted small" aria-live="polite">{t("reports.queue.count", { count: reports.length })}</span>}
      </div>

      {failed && (
        <p role="alert" className="error">
          {t("errors.generic")}
        </p>
      )}
      {!failed && reports === null && <p className="muted">{t("common.loading")}</p>}
      {reports && reports.length === 0 && (
        <p className="panel-quiet">{t(status === "open" ? "reports.queue.emptyOpen" : "reports.queue.emptyClosed")}</p>
      )}

      {[...groups].map(([moduleId, items]) => (
        <section key={moduleId} className="report-group" aria-labelledby={`g-${moduleId}`}>
          <h2 id={`g-${moduleId}`}>{heading(moduleId, items[0].course_id)}</h2>
          <ul className="report-list">
            {items.map((report) => (
              <li key={report.id} className="panel report-item">
                <div className="report-meta">
                  <strong>
                    {report.target.type === "module_page"
                      ? t("reports.queue.slide", { page: report.target.page })
                      : t("reports.queue.question")}
                  </strong>
                  <span className="muted small">{t("reports.queue.by", { role: t(`reports.queue.role.${report.reporter_role}`) })}</span>
                  <span className="faint small">{new Date(report.created_at).toLocaleString(i18n.language)}</span>
                  <Link className="small" to={targetLink(report)}>
                    {report.target.type === "module_page" ? t("reports.queue.openSlide") : t("reports.queue.openTest")}
                  </Link>
                </div>
                <p className="report-note">{report.note}</p>
                {report.status === "open" ? (
                  <CloseForm report={report} onClosed={refresh} />
                ) : (
                  <p className="muted small">
                    {t("reports.queue.closedWith")} <q>{report.owner_note}</q>
                  </p>
                )}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}
