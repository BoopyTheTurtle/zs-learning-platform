import { useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import type { QuestionDraftRequest } from "./types";

interface Props {
  /** A run is going; the form waits. */
  busy: boolean;
  /** The module's slide count, when known, bounds the page fields. */
  pageCount: number | null;
  /** The module's own pages (#241); the page fields stay inside them. */
  firstPage?: number | null;
  lastPage?: number | null;
  onDraft: (body: QuestionDraftRequest) => void;
}

const LEVELS = [1, 2, 3] as const;

/**
 * How to steer one AI drafting run (AUT-02, AUT-04): how many questions, how many free-text, which
 * levels, and which pages. The body goes to POST /v1/modules/{id}/question-drafts; core checks it
 * again. The run still files drafts only; a content owner approves.
 */
export default function DraftSteerForm({ busy, pageCount, firstPage, lastPage, onDraft }: Props) {
  const { t } = useTranslation();
  const [count, setCount] = useState("8");
  const [freeText, setFreeText] = useState("2");
  const [levels, setLevels] = useState<number[]>([1, 2, 3]);
  const [first, setFirst] = useState("");
  const [last, setLast] = useState("");
  const [problem, setProblem] = useState<string | null>(null);

  function toggle(level: number) {
    setLevels((now) => (now.includes(level) ? now.filter((l) => l !== level) : [...now, level].sort()));
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const n = Number(count);
    const free = Number(freeText);
    if (!Number.isInteger(n) || n < 1 || n > 20) return setProblem("count");
    if (!Number.isInteger(free) || free < 0 || free > n) return setProblem("freeText");
    if (levels.length === 0) return setProblem("levels");
    const body: QuestionDraftRequest = { count: n, free_text_count: free, levels };
    if (first !== "" || last !== "") {
      const a = Number(first);
      const b = Number(last);
      const top = lastPage ?? pageCount ?? Infinity;
      if (!Number.isInteger(a) || !Number.isInteger(b) || a < (firstPage ?? 1) || b < a || b > top) return setProblem("pages");
      body.pages = { first: a, last: b };
    }
    setProblem(null);
    onDraft(body);
  }

  return (
    <details className="ca-steer">
      <summary>{t("courseAdmin.modules.steer.title")}</summary>
      <form onSubmit={submit} className="ca-steer-form">
        <label>
          {t("courseAdmin.modules.steer.count")}
          <input type="number" min={1} max={20} value={count} onChange={(e) => setCount(e.target.value)} />
        </label>
        <label>
          {t("courseAdmin.modules.steer.freeText")}
          <input type="number" min={0} max={20} value={freeText} onChange={(e) => setFreeText(e.target.value)} />
        </label>
        <fieldset>
          <legend>{t("courseAdmin.modules.steer.levels")}</legend>
          {LEVELS.map((level) => (
            <label key={level} className="inline">
              <input type="checkbox" checked={levels.includes(level)} onChange={() => toggle(level)} />
              {t(`courseAdmin.modules.steer.level.${level}`)}
            </label>
          ))}
        </fieldset>
        <fieldset>
          <legend>{t("courseAdmin.modules.steer.pages")}</legend>
          <label className="inline">
            {t("courseAdmin.modules.steer.first")}
            <input type="number" min={1} value={first} onChange={(e) => setFirst(e.target.value)} />
          </label>
          <label className="inline">
            {t("courseAdmin.modules.steer.last")}
            <input type="number" min={1} value={last} onChange={(e) => setLast(e.target.value)} />
          </label>
          <p className="muted small">{t("courseAdmin.modules.steer.pagesHelp")}</p>
        </fieldset>
        {problem && (
          <p role="alert" className="error small">
            {t(`courseAdmin.modules.steer.problem.${problem}`)}
          </p>
        )}
        <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
          {busy ? t("courseAdmin.modules.drafting") : t("courseAdmin.modules.steer.run")}
        </button>
      </form>
    </details>
  );
}
