import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent, MouseEvent } from "react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import { NOTE_MAX, toWire } from "./types";
import type { ProblemReport, ReportTarget } from "./types";
import "../reports.css";

export interface ReportProblemProps {
  /** What the report is about: a test question (`questionId`), or a slide (`moduleId` and `page`). */
  target: ReportTarget;
  /** Extra class names for the button, for example `btn-sm`. */
  className?: string;
}

type Phase = "writing" | "sending" | "sent";

/**
 * A small "report a problem" button and the dialog it opens (LRN-15). The reporter writes a short
 * note; the report reaches the course owner's queue with the question or slide attached. The item
 * stays live. The report names the reporter's role and nothing else, and no AI reads it.
 *
 * Use it on a test question (`target={{ type: "question", questionId }}`) or on a slide
 * (`target={{ type: "module_page", moduleId, page }}`). The dialog is the browser's modal dialog:
 * it traps focus, Escape closes it, and focus returns to the button. Key presses inside it stop
 * there, so a viewer's page-turn keys do not fire behind it.
 */
export default function ReportProblem({ target, className = "" }: ReportProblemProps) {
  const { t } = useTranslation();
  const { post } = useAuth();
  const dialog = useRef<HTMLDialogElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [phase, setPhase] = useState<Phase>("writing");
  const [error, setError] = useState<string | null>(null);
  const ids = { title: useId(), hint: useId(), error: useId() };

  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (open && !element.open) element.showModal();
    if (!open && element.open) element.close();
  }, [open]);

  function show() {
    setNote("");
    setPhase("writing");
    setError(null);
    setOpen(true);
  }

  function onKeyDown(event: KeyboardEvent<HTMLDialogElement>) {
    event.stopPropagation();
  }

  function onBackdrop(event: MouseEvent<HTMLDialogElement>) {
    if (event.target === dialog.current && phase !== "sending") setOpen(false);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const text = note.trim();
    if (!text || phase === "sending") return;
    setPhase("sending");
    setError(null);
    try {
      await post<ProblemReport>("/v1/problem-reports", { target: toWire(target), note: text });
      setPhase("sent");
    } catch (failure) {
      const status = failure instanceof ApiError ? failure.status : 0;
      setError(status === 404 ? t("reports.errorGone") : t("reports.error"));
      setPhase("writing");
      field.current?.focus();
    }
  }

  const what = target.type === "question" ? t("reports.whatQuestion") : t("reports.whatSlide");
  const left = NOTE_MAX - note.length;

  return (
    <>
      <button type="button" className={`btn btn-secondary btn-sm report-button ${className}`.trim()} onClick={show}>
        {t("reports.button")}
      </button>
      <dialog
        ref={dialog}
        className="report-dialog"
        aria-labelledby={ids.title}
        onKeyDown={onKeyDown}
        onClick={onBackdrop}
        onClose={() => setOpen(false)}
      >
        {phase === "sent" ? (
          <div className="report-body" role="status">
            <h2 id={ids.title}>{t("reports.sentTitle")}</h2>
            <p>{t("reports.sentBody")}</p>
            <div className="report-actions">
              <button type="button" className="btn btn-primary" autoFocus onClick={() => setOpen(false)}>
                {t("reports.close")}
              </button>
            </div>
          </div>
        ) : (
          <form className="report-body" onSubmit={submit} noValidate>
            <h2 id={ids.title}>{t("reports.title", { what })}</h2>
            <label>
              <span>{t("reports.noteLabel")}</span>
              <textarea
                ref={field}
                value={note}
                maxLength={NOTE_MAX}
                required
                rows={5}
                disabled={phase === "sending"}
                aria-describedby={`${ids.hint}${error ? ` ${ids.error}` : ""}`}
                aria-invalid={error ? true : undefined}
                onChange={(event) => setNote(event.target.value)}
              />
            </label>
            <p id={ids.hint} className="tiny faint">
              {t("reports.hint")} <span aria-hidden="true">· {left}</span>
            </p>
            {error && (
              <p id={ids.error} role="alert" className="error">
                {error}
              </p>
            )}
            <div className="report-actions">
              <button type="button" className="btn btn-secondary" disabled={phase === "sending"} onClick={() => setOpen(false)}>
                {t("reports.cancel")}
              </button>
              <button type="submit" className="btn btn-primary" disabled={!note.trim() || phase === "sending"}>
                {phase === "sending" ? t("reports.sending") : t("reports.submit")}
              </button>
            </div>
          </form>
        )}
      </dialog>
    </>
  );
}
