import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { useCoreGet } from "../auth/useCoreGet";
import type { CourseProgress, Module, ModuleProgress } from "../courses/types";
import ModuleSummary from "../courses/ModuleSummary";
import AskAboutSlide from "../knowledge/AskAboutSlide";
import PageViewer from "../knowledge/PageViewer";
import { localized } from "../ui/code";
import { ArrowBox, Meter } from "../ui/marks";
import "../courses.css";

/** A page counts as viewed once it has stayed on screen this long, so flipping past does not count. */
const DWELL_MS = 1200;

/**
 * One module: its document slide by slide in the shared viewer (LRN-09). Each slide the learner
 * stays on is reported to core, debounced; a failure is ignored quietly because the next slide
 * tries again and the learner can still read. The open slide lives in the URL (?p=).
 */
export default function ModulePage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const { moduleId = "" } = useParams();
  const { put } = useAuth();
  const [params, setParams] = useSearchParams();
  const loaded = useCoreGet<Module>(`/v1/modules/${encodeURIComponent(moduleId)}`);
  const courseId = loaded.state === "ready" ? loaded.data.course_id : null;
  const initial = useCoreGet<CourseProgress>(courseId ? `/v1/courses/${encodeURIComponent(courseId)}/progress` : null);
  const [latest, setLatest] = useState<ModuleProgress | null>(null);
  const sent = useRef(new Set<string>());

  const first = loaded.state === "ready" ? loaded.data.first_page ?? 1 : 1;
  const last = loaded.state === "ready" ? loaded.data.last_page ?? null : null;
  const asked = Number(params.get("p")) || first;
  // A module with a range shows its pages only, whatever the address says (#241).
  const page = Math.max(first, last === null ? asked : Math.min(asked, last));
  const onPageChange = useCallback(
    (next: number) => setParams({ p: String(next) }, { replace: true }),
    [setParams],
  );

  const ready = loaded.state === "ready";
  useEffect(() => {
    if (!ready) return;
    const timer = window.setTimeout(() => {
      if (sent.current.has(`${moduleId}:${page}`)) return;
      put<ModuleProgress>(`/v1/modules/${encodeURIComponent(moduleId)}/viewed-slides/${page}`, undefined)
        .then((progress) => {
          sent.current.add(`${moduleId}:${page}`);
          setLatest(progress);
        })
        .catch(() => undefined);
    }, DWELL_MS);
    return () => window.clearTimeout(timer);
  }, [ready, moduleId, page, put]);

  if (loaded.state === "loading") return <p className="muted">{t("common.loading")}</p>;
  if (loaded.state === "error") {
    return (
      <>
        <Link className="back" to="/courses">
          ← {t("courses.title")}
        </Link>
        <p role="alert" className="error">{loaded.status === 404 ? t("courses.moduleNotFound") : t("errors.generic")}</p>
      </>
    );
  }

  const { data } = loaded;
  const progress = (latest?.module_id === data.id ? latest : null) ?? (initial.state === "ready" ? initial.data.modules.find((m) => m.module_id === data.id) : undefined);
  const total = progress?.slide_count ?? (data.first_page != null && data.last_page != null ? data.last_page - data.first_page + 1 : data.page_count);
  const viewed = progress?.slides_viewed ?? 0;
  const summary = t("courses.slidesViewed", { viewed, total: total ?? "?" });

  return (
    <>
      <Link className="back" to={`/courses/${data.course_id}`}>
        ← {t("courses.backToCourse")}
      </Link>
      <header className="course-head">
        <span className="eyebrow">{t("courses.module", { n: data.position })}</span>
        <h1>{localized(data.title, lang)}</h1>
        <div className="readbar">
          <Meter value={total ? (viewed / total) * 100 : 0} label={summary} />
          <span className="tiny faint" aria-live="polite">{summary}</span>
        </div>
      </header>

      <PageViewer versionId={data.version_id} page={page} onPageChange={onPageChange} reportModuleId={data.id} firstPage={data.first_page} lastPage={data.last_page} />

      <AskAboutSlide documentId={data.document_id} page={page} />

      <ModuleSummary moduleId={data.id} lang={lang} />

      <section className="module-test panel" aria-labelledby="module-test-title">
        <h2 id="module-test-title" className="section-title">{t("courses.test.title")}</h2>
        {progress?.test.passed ? (
          <p className="small">{t("courses.test.passed", { score: progress.test.best_score_percent ?? 0 })}</p>
        ) : (
          <p className="muted small">{t("courses.test.hint", { mark: progress?.test.pass_mark_percent ?? 80 })}</p>
        )}
        {progress?.test.awaiting_review && <p className="muted small">{t("courses.test.awaitingReview")}</p>}
        <Link className="btn btn-primary btn-block" to={`/modules/${data.id}/test`}>
          {progress?.test.attempts ? t("courses.test.again") : t("courses.test.take")}
          <ArrowBox />
        </Link>
      </section>

      <section className="module-test panel" aria-labelledby="module-practice-title">
        <h2 id="module-practice-title" className="section-title">{t("practice.title")}</h2>
        <p className="muted small">{t("practice.moduleHint")} {t("practice.safe")}</p>
        <Link className="btn btn-secondary btn-block" to={`/modules/${data.id}/practice`}>
          {t("practice.start")}
        </Link>
      </section>
    </>
  );
}
