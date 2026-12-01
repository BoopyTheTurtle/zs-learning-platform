import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import ReportProblem from "../reports/ReportProblem";
import { useKnowledgeBlob } from "./useKnowledgeBlob";
import { useKnowledgeGet } from "./useKnowledgeGet";
import type { PageList } from "./types";

interface Props {
  /** The document version to show. Only a published version the caller may read has pages. */
  versionId: string;
  /** The page or slide on show, counted from 1. */
  page: number;
  /** Called with the new page when the reader steps, jumps, or presses a key. */
  onPageChange: (page: number) => void;
  /** When set, the viewer shows a close button and closes on Escape. */
  onClose?: () => void;
  /** Take keyboard focus when the viewer mounts, so a keyboard user lands on it. */
  autoFocus?: boolean;
  /**
   * When the pages are the slides of a course module, its ID. The viewer then offers "report a
   * problem" on the slide on show (LRN-15). Leave it out for a plain document, as on the search page.
   */
  reportModuleId?: string;
  /** The module's first and last page (#241): the viewer shows nothing outside them. */
  firstPage?: number | null;
  lastPage?: number | null;
}

function typingTarget(target: EventTarget | null): boolean {
  return target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName);
}

/**
 * One page image of a document version with next and previous (AST-07, DOC-11). The search page
 * and the module view share it. Page images need the bearer token, so they load as blob URLs.
 * Keys: left and right arrows (or PageUp and PageDown) step, Home and End jump, Escape closes.
 */
export default function PageViewer({ versionId, page, onPageChange, onClose, autoFocus, reportModuleId, firstPage, lastPage }: Props) {
  const { t } = useTranslation();
  const list = useKnowledgeGet<PageList>(`/v1/versions/${versionId}/pages`);
  const count = list.state === "ready" ? list.data.page_count : null;
  const title = list.state === "ready" ? list.data.document_title : "";
  const low = firstPage ?? 1;
  const high = lastPage !== null && lastPage !== undefined && count !== null ? Math.min(lastPage, count) : count;
  const current = high === null ? Math.max(page, low) : Math.min(Math.max(page, low), high);
  const image = useKnowledgeBlob(`/v1/versions/${versionId}/pages/${current}/image`);
  const root = useRef<HTMLElement>(null);

  useEffect(() => {
    if (autoFocus) root.current?.focus();
  }, [autoFocus, versionId]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.altKey || event.ctrlKey || event.metaKey || typingTarget(event.target)) return;
      const steps: Record<string, number | undefined> = {
        ArrowLeft: current - 1,
        PageUp: current - 1,
        ArrowRight: current + 1,
        PageDown: current + 1,
        Home: low,
        End: high ?? undefined,
      };
      if (event.key === "Escape" && onClose) {
        onClose();
      } else if (steps[event.key] !== undefined && high !== null) {
        const next = Math.min(Math.max(steps[event.key]!, low), high);
        if (next !== current) onPageChange(next);
      } else {
        return;
      }
      event.preventDefault();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [low, high, current, onClose, onPageChange]);

  if (list.state === "error") {
    return (
      <section className="viewer" ref={root} tabIndex={-1} aria-label={t("viewer.title")}>
        <p role="alert" className="error">
          {list.status === 404 ? t("viewer.notFound") : t("viewer.error")}
        </p>
        {onClose && (
          <button type="button" className="btn btn-secondary btn-sm" onClick={onClose}>
            {t("viewer.close")}
          </button>
        )}
      </section>
    );
  }

  const alt = t("viewer.alt", { title, page: current });
  return (
    <section className="viewer" ref={root} tabIndex={-1} aria-label={title || t("viewer.title")}>
      <header className="viewer-head">
        <div>
          <h2 className="viewer-title">{title || t("common.loading")}</h2>
          <p className="muted small" aria-live="polite" data-testid="viewer-position">
            {high !== null && t("viewer.position", { page: current - low + 1, count: high - low + 1 })}
          </p>
        </div>
        {onClose && (
          <button type="button" className="btn btn-secondary btn-sm" onClick={onClose}>
            {t("viewer.close")}
          </button>
        )}
      </header>

      <div className="viewer-stage">
        {image.state === "ready" && <img src={image.url} alt={alt} />}
        {image.state === "loading" && <p className="muted">{t("common.loading")}</p>}
        {image.state === "error" && (
          <p role="alert" className="error">
            {t("viewer.imageError")}
          </p>
        )}
      </div>

      <nav className="viewer-nav" aria-label={t("viewer.nav")}>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          disabled={current <= low}
          onClick={() => onPageChange(current - 1)}
        >
          ← {t("viewer.previous")}
        </button>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          disabled={high === null || current >= high}
          onClick={() => onPageChange(current + 1)}
        >
          {t("viewer.next")} →
        </button>
      </nav>
      <p className="faint tiny viewer-keys">{t("viewer.keys")}</p>
      {reportModuleId && count !== null && (
        <div className="viewer-report">
          <ReportProblem target={{ type: "module_page", moduleId: reportModuleId, page: current }} />
        </div>
      )}
    </section>
  );
}
