import { useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import type { Module } from "../courses/types";
import { coreDetail, errorKey, OUTCOMES_MAX, pageRange } from "./logic";

export interface ModuleManage {
  first: boolean;
  last: boolean;
  /** Move the module one place up (-1) or down (1); the page sends the whole order. */
  onMove: (delta: -1 | 1) => Promise<void>;
  onSaved: (module: Module) => void;
  onRemoved: (moduleId: string) => void;
}

interface Props extends ModuleManage {
  module: Module;
}

/**
 * What an instructor changes on a module of an unpublished course (CNT-01): title and learning
 * outcomes (PATCH /v1/modules/{id}), its place (PUT /v1/courses/{id}/modules/order, sent by the
 * page), and removal (DELETE /v1/modules/{id}), which asks first. Core refuses all three on a
 * published course and refuses to remove a module a learner has attempted; the reason shows here.
 */
export default function ModuleEditor({ module, first, last, onMove, onSaved, onRemoved }: Props) {
  const { t } = useTranslation();
  const { patch, del } = useAuth();
  const [editing, setEditing] = useState(false);
  const [asking, setAsking] = useState(false);
  const [titleLv, setTitleLv] = useState("");
  const [titleEn, setTitleEn] = useState("");
  const [outcomes, setOutcomes] = useState("");
  const [firstPage, setFirstPage] = useState("");
  const [lastPage, setLastPage] = useState("");
  const [badPages, setBadPages] = useState(false);
  const [busy, setBusy] = useState(false);
  const [missing, setMissing] = useState(false);
  const [saved, setSaved] = useState(false);
  const [failure, setFailure] = useState<unknown>(null);

  function startEdit() {
    setTitleLv(module.title.lv);
    setTitleEn(module.title.en ?? "");
    setOutcomes(module.outcomes ?? "");
    setFirstPage(module.first_page == null ? "" : String(module.first_page));
    setLastPage(module.last_page == null ? "" : String(module.last_page));
    setBadPages(false);
    setMissing(false);
    setSaved(false);
    setFailure(null);
    setAsking(false);
    setEditing(true);
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setSaved(false);
    setFailure(null);
    try {
      await action();
    } catch (error) {
      setFailure(error);
    } finally {
      setBusy(false);
    }
  }

  function save(event: FormEvent) {
    event.preventDefault();
    setMissing(!titleLv.trim());
    const range = pageRange(firstPage, lastPage);
    setBadPages(range === "bad");
    if (!titleLv.trim() || range === "bad") return;
    const next = range ?? { first_page: null, last_page: null };
    const changed = next.first_page !== (module.first_page ?? null) || next.last_page !== (module.last_page ?? null);
    void run(async () => {
      // An empty text clears the outcomes; core stores null.
      onSaved(await patch<Module>(`/v1/modules/${module.id}`, { title: { lv: titleLv.trim(), en: titleEn.trim() }, outcomes: outcomes.trim(), ...(changed ? next : {}) }));
      setEditing(false);
      setSaved(true);
    });
  }

  const remove = () =>
    run(async () => {
      try {
        await del(`/v1/modules/${module.id}`);
      } finally {
        setAsking(false);
      }
      onRemoved(module.id);
    });

  return (
    <>
      {editing ? (
        <form className="upload ca-form" onSubmit={save} noValidate>
          <label>
            <span>{t("courseAdmin.modules.titleLv")}</span>
            <input type="text" maxLength={200} required value={titleLv} onChange={(e) => setTitleLv(e.target.value)} />
          </label>
          <label>
            <span>{t("courseAdmin.modules.titleEn")}</span>
            <input type="text" maxLength={200} value={titleEn} onChange={(e) => setTitleEn(e.target.value)} />
          </label>
          <label>
            <span>{t("courseAdmin.modules.outcomesField")}</span>
            <textarea maxLength={OUTCOMES_MAX} value={outcomes} onChange={(e) => setOutcomes(e.target.value)} />
            <small className="muted">{t("courseAdmin.modules.outcomesHelp")}</small>
            <small className="muted ca-count">{t("courseAdmin.modules.outcomesCount", { count: outcomes.length })}</small>
          </label>
          <fieldset className="ca-pages">
            <legend>{t("courseAdmin.pages.legend")}</legend>
            <label>
              <span>{t("courseAdmin.pages.first")}</span>
              <input type="number" min={1} value={firstPage} onChange={(e) => setFirstPage(e.target.value)} />
            </label>
            <label>
              <span>{t("courseAdmin.pages.last")}</span>
              <input type="number" min={1} value={lastPage} onChange={(e) => setLastPage(e.target.value)} />
            </label>
            <small className="muted">{t("courseAdmin.pages.help")}</small>
          </fieldset>
          <div className="ca-actions">
            <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
              {busy ? t("courseAdmin.modules.saving") : t("courseAdmin.modules.save")}
            </button>
            <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => setEditing(false)}>
              {t("courseAdmin.modules.cancel")}
            </button>
          </div>
          {badPages && (
            <p role="alert" className="error">
              {t("courseAdmin.pages.invalid")}
            </p>
          )}
          {missing && (
            <p role="alert" className="error">
              {t("courseAdmin.modules.titleRequired")}
            </p>
          )}
        </form>
      ) : asking ? (
        <div className="ca-actions">
          <p className="notice warn">{t("courseAdmin.modules.removeAsk")}</p>
          <button type="button" className="btn btn-danger btn-sm" disabled={busy} onClick={() => void remove()}>
            {t("courseAdmin.modules.removeYes")}
          </button>
          <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => setAsking(false)}>
            {t("courseAdmin.modules.cancel")}
          </button>
        </div>
      ) : (
        <div className="ca-actions">
          <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={startEdit}>
            {t("courseAdmin.modules.edit")}
          </button>
          <button type="button" className="btn btn-secondary btn-sm" disabled={busy || first} onClick={() => void run(() => onMove(-1))}>
            <span aria-hidden="true">↑</span> {t("courseAdmin.modules.moveUp")}
          </button>
          <button type="button" className="btn btn-secondary btn-sm" disabled={busy || last} onClick={() => void run(() => onMove(1))}>
            <span aria-hidden="true">↓</span> {t("courseAdmin.modules.moveDown")}
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={busy}
            onClick={() => {
              setSaved(false);
              setFailure(null);
              setAsking(true);
            }}
          >
            {t("courseAdmin.modules.remove")}
          </button>
        </div>
      )}
      {saved && (
        <p className="notice" role="status">
          {t("courseAdmin.modules.saved")}
        </p>
      )}
      {failure !== null && (
        <p role="alert" className="error">
          {t(`courseAdmin.error.${errorKey(failure)}`)}
          {coreDetail(failure) && <span className="faint small"> ({coreDetail(failure)})</span>}
        </p>
      )}
    </>
  );
}
