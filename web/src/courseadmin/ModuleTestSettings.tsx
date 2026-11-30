import { useCallback, useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import type { Module } from "../courses/types";
import type { TestInfo } from "../moduletest/types";
import { coreDetail, errorKey } from "./logic";

function whole(text: string): number | null {
  return /^\d+$/.test(text.trim()) ? Number(text) : null;
}

/**
 * The pass mark and attempt limit of one module test (CNT-01), for an instructor: core lets no
 * other role set a module test. It reads GET /v1/modules/{id}/test when opened and saves with
 * PATCH /v1/tests/{id}; `max_attempts: null` lifts the limit. A change applies to attempts started
 * afterwards, and core writes the audit event.
 */
export default function ModuleTestSettings({ module }: { module: Module }) {
  const { t } = useTranslation();
  const { get, patch } = useAuth();
  const [open, setOpen] = useState(false);
  const [test, setTest] = useState<TestInfo | null | "failed">(null);
  const [mark, setMark] = useState("");
  const [unlimited, setUnlimited] = useState(true);
  const [limit, setLimit] = useState("2");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<"passMark" | "attempts" | null>(null);
  const [failure, setFailure] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const headingId = `ca-test-${module.id}`;

  const load = useCallback(() => {
    setTest(null);
    get<TestInfo>(`/v1/modules/${module.id}/test`)
      .then((loaded) => {
        setTest(loaded);
        setMark(String(loaded.pass_mark_percent));
        setUnlimited(loaded.max_attempts === null);
        if (loaded.max_attempts !== null) setLimit(String(loaded.max_attempts));
      })
      .catch(() => setTest("failed"));
  }, [get, module.id]);

  function show() {
    setSaved(false);
    setFailure(null);
    setProblem(null);
    setOpen(true);
    load();
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!test || test === "failed") return;
    setFailure(null);
    const passMark = whole(mark);
    const attempts = unlimited ? null : whole(limit);
    const wrong = passMark === null || passMark < 1 || passMark > 100 ? "passMark" : !unlimited && (attempts === null || attempts < 1) ? "attempts" : null;
    setProblem(wrong);
    if (wrong) return;
    setBusy(true);
    try {
      setTest(await patch<TestInfo>(`/v1/tests/${test.id}`, { pass_mark_percent: passMark, max_attempts: attempts }));
      setSaved(true);
      setOpen(false);
    } catch (error) {
      setFailure(error);
    } finally {
      setBusy(false);
    }
  }

  const known = test !== null && test !== "failed" ? test : null;

  if (!open) {
    return (
      <div className="ca-actions">
        <button type="button" className="btn btn-secondary btn-sm" onClick={show}>
          {t("courseAdmin.test.open")}
        </button>
        {known && (
          <span className="muted small">
            {t("courseAdmin.test.summary", {
              mark: known.pass_mark_percent,
              attempts: known.max_attempts === null ? t("courseAdmin.test.attemptsUnlimited") : t("courseAdmin.test.attemptsLimited", { count: known.max_attempts }),
            })}
          </span>
        )}
        {saved && (
          <span className="notice" role="status">
            {t("courseAdmin.test.saved")}
          </span>
        )}
      </div>
    );
  }

  return (
    <section className="panel" aria-labelledby={headingId}>
      <h4 id={headingId}>{t("courseAdmin.test.heading")}</h4>
      {test === null && <p className="muted">{t("common.loading")}</p>}
      {test === "failed" && (
        <div className="ca-actions">
          <p role="alert" className="error">
            {t("courseAdmin.test.loadError")}
          </p>
          <button type="button" className="btn btn-secondary btn-sm" onClick={load}>
            {t("courseAdmin.test.retry")}
          </button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => setOpen(false)}>
            {t("courseAdmin.test.cancel")}
          </button>
        </div>
      )}
      {known && (
        <form className="upload ca-form" aria-labelledby={headingId} onSubmit={(event) => void save(event)} noValidate>
          <label>
            <span>{t("courseAdmin.test.passMark")}</span>
            <input type="number" inputMode="numeric" min={1} max={100} value={mark} disabled={busy} onChange={(e) => setMark(e.target.value)} />
          </label>
          <label className="qq-check">
            <input type="checkbox" checked={unlimited} disabled={busy} onChange={(e) => setUnlimited(e.target.checked)} />
            <span>{t("courseAdmin.test.unlimited")}</span>
          </label>
          {!unlimited && (
            <label>
              <span>{t("courseAdmin.test.maxAttempts")}</span>
              <input type="number" inputMode="numeric" min={1} value={limit} disabled={busy} onChange={(e) => setLimit(e.target.value)} />
            </label>
          )}
          <p className="muted small">{t("courseAdmin.test.help")}</p>
          <div className="ca-actions">
            <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
              {busy ? t("courseAdmin.test.saving") : t("courseAdmin.test.save")}
            </button>
            <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => setOpen(false)}>
              {t("courseAdmin.test.cancel")}
            </button>
          </div>
          {problem && (
            <p role="alert" className="error">
              {t(problem === "passMark" ? "courseAdmin.test.passMarkInvalid" : "courseAdmin.test.attemptsInvalid")}
            </p>
          )}
          {failure !== null && (
            <p role="alert" className="error">
              {t(`courseAdmin.error.${errorKey(failure)}`)}
              {coreDetail(failure) && <span className="faint small"> ({coreDetail(failure)})</span>}
            </p>
          )}
        </form>
      )}
    </section>
  );
}
