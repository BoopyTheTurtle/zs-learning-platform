import { useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { TEXT_MAX, WEIGHT_MAX, WEIGHT_MIN } from "./types";
import type { Bilingual, Question, QuestionLevel, QuestionPatch } from "./types";

interface Props {
  question: Question;
  busy: boolean;
  error: string | null;
  onSave: (patch: QuestionPatch) => void;
  onCancel: () => void;
  /** The form's name; the default says "edit". The form for a new question names itself. */
  label?: string;
  /** The line above the buttons; the default speaks to the content owner. */
  note?: string;
  saveLabel?: string;
  /** Fields the caller adds at the top of the form (the type and the source slide of a new question). */
  children?: ReactNode;
}

interface OptionDraft {
  id?: string;
  text: string;
  /** The English text, kept as the owner left it; this form edits Latvian only. */
  en?: string;
  correct: boolean;
}

/** The first rule the draft breaks, as an i18n key under `questions.edit.invalid`, or null. */
export function invalidReason(
  type: Question["type"],
  text: string,
  options: { text: string; correct: boolean }[],
  points: string[],
  /** Checked when given: core stores no question without a Latvian explanation. */
  explanation?: string,
): "text" | "options" | "correct" | "single" | "points" | "explanation" | null {
  if (!text.trim()) return "text";
  if (type === "free_text") {
    if (!points.some((p) => p.trim())) return "points";
  } else {
    const filled = options.filter((o) => o.text.trim());
    if (filled.length < 2 || filled.length !== options.length) return "options";
    const right = filled.filter((o) => o.correct).length;
    if (right === 0) return "correct";
    if (type === "single" && right !== 1) return "single";
  }
  if (explanation !== undefined && !explanation.trim()) return "explanation";
  return null;
}

/**
 * The edit form for one question (CNT-02), for the content owner in the queue and for an author
 * on the course page; a blank question makes it the form for a new one. It changes the Latvian
 * wording, the answers, and the expected points; the English text, ids, and everything else stay
 * as they are. Saving keeps the question a draft: only the owner's approval publishes it.
 */
export default function QuestionEditor({ question, busy, error, onSave, onCancel, label, note, saveLabel, children }: Props) {
  const { t } = useTranslation();
  const [text, setText] = useState(question.text.lv);
  const [explanation, setExplanation] = useState(question.explanation.lv);
  const [options, setOptions] = useState<OptionDraft[]>(
    (question.options ?? []).map((o) => ({ id: o.id, text: o.text.lv, en: o.text.en, correct: o.correct })),
  );
  // `weight` holds what is typed; `weightOf` reads it as a whole number from 1 to 10.
  const [points, setPoints] = useState<{ lv: string; en?: string; weight: string }[]>(
    (question.expected_points ?? []).map((p) => ({ lv: p.lv, en: p.en, weight: String(p.weight ?? WEIGHT_MIN) })),
  );
  const [grader, setGrader] = useState<"ai" | "human">(question.grader ?? "human");
  const [level, setLevel] = useState<QuestionLevel | null>(question.level ?? null);
  const [shown, setShown] = useState(false);

  const free = question.type === "free_text";
  const reason = invalidReason(question.type, text, options, points.map((p) => p.lv), explanation);

  function setCorrect(index: number, correct: boolean) {
    setOptions((list) =>
      list.map((o, i) => (question.type === "single" ? { ...o, correct: i === index } : i === index ? { ...o, correct } : o)),
    );
  }

  function weightOf(typed: string): number {
    const n = Math.round(Number(typed));
    return Number.isFinite(n) ? Math.min(WEIGHT_MAX, Math.max(WEIGHT_MIN, n)) : WEIGHT_MIN;
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    setShown(true);
    if (reason || busy) return;
    const same = (old: Bilingual | undefined, lv: string): Bilingual => ({ ...(old ?? {}), lv: lv.trim() });
    const patch: QuestionPatch = {
      text: same(question.text, text),
      explanation: same(question.explanation, explanation),
    };
    if (level !== (question.level ?? null)) patch.level = level;
    if (free) {
      patch.expected_points = points
        .filter((p) => p.lv.trim())
        .map((p) => ({ ...(p.en !== undefined ? { en: p.en } : {}), lv: p.lv.trim(), weight: weightOf(p.weight) }));
      patch.grader = grader;
    } else {
      patch.options = options.map((o) => ({
        ...(o.id ? { id: o.id } : {}),
        text: { ...(o.en !== undefined ? { en: o.en } : {}), lv: o.text.trim() },
        correct: o.correct,
      }));
    }
    onSave(patch);
  }

  return (
    <form className="qq-edit" onSubmit={submit} noValidate aria-label={label ?? t("questions.edit.title")}>
      {children}
      <label>
        <span>{t("questions.edit.text")}</span>
        <textarea value={text} maxLength={TEXT_MAX} rows={3} onChange={(e) => setText(e.target.value)} />
      </label>

      {!free && (
        <fieldset className="qq-options">
          <legend>{t(question.type === "single" ? "questions.edit.optionsSingle" : "questions.edit.optionsMulti")}</legend>
          {options.map((option, i) => (
            <div key={option.id || `new-${i}`} className="qq-option-row">
              <input
                type={question.type === "single" ? "radio" : "checkbox"}
                name={`correct-${question.id}`}
                checked={option.correct}
                aria-label={t("questions.edit.isCorrect", { n: i + 1 })}
                onChange={(e) => setCorrect(i, e.target.checked)}
              />
              <input
                type="text"
                value={option.text}
                maxLength={TEXT_MAX}
                aria-label={t("questions.edit.optionText", { n: i + 1 })}
                onChange={(e) => setOptions((list) => list.map((o, j) => (j === i ? { ...o, text: e.target.value } : o)))}
              />
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={options.length <= 2}
                onClick={() => setOptions((list) => list.filter((_, j) => j !== i))}
              >
                {t("questions.edit.removeOption")}
              </button>
            </div>
          ))}
          <div>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setOptions((list) => [...list, { text: "", correct: false }])}
            >
              {t("questions.edit.addOption")}
            </button>
          </div>
        </fieldset>
      )}

      {free && (
        <>
          <fieldset className="qq-options">
            <legend>{t("questions.edit.points")}</legend>
            {points.map((point, i) => (
              <div key={i} className="qq-option-row qq-point-row">
                <input
                  type="text"
                  value={point.lv}
                  maxLength={TEXT_MAX}
                  aria-label={t("questions.edit.pointText", { n: i + 1 })}
                  onChange={(e) => setPoints((list) => list.map((p, j) => (j === i ? { ...p, lv: e.target.value } : p)))}
                />
                <input
                  type="number"
                  className="qq-weight"
                  inputMode="numeric"
                  min={WEIGHT_MIN}
                  max={WEIGHT_MAX}
                  step={1}
                  value={point.weight}
                  aria-label={t("questions.edit.pointWeight", { n: i + 1 })}
                  onChange={(e) => setPoints((list) => list.map((p, j) => (j === i ? { ...p, weight: e.target.value } : p)))}
                />
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={points.length <= 1}
                  onClick={() => setPoints((list) => list.filter((_, j) => j !== i))}
                >
                  {t("questions.edit.removePoint")}
                </button>
              </div>
            ))}
            <div>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setPoints((list) => [...list, { lv: "", weight: String(WEIGHT_MIN) }])}
              >
                {t("questions.edit.addPoint")}
              </button>
            </div>
            <p className="muted small">{t("questions.edit.weightHint")}</p>
          </fieldset>
          <label>
            <span>{t("questions.edit.grader")}</span>
            <select value={grader} onChange={(e) => setGrader(e.target.value as "ai" | "human")}>
              <option value="human">{t("questions.grader.human")}</option>
              <option value="ai">{t("questions.grader.ai")}</option>
            </select>
          </label>
        </>
      )}

      <label>
        <span>{t("questions.edit.level")}</span>
        <select
          value={level ?? ""}
          onChange={(e) => setLevel(e.target.value ? (Number(e.target.value) as QuestionLevel) : null)}
        >
          <option value="">{t("questions.level.unset")}</option>
          <option value="1">{t("questions.level.1")}</option>
          <option value="2">{t("questions.level.2")}</option>
          <option value="3">{t("questions.level.3")}</option>
        </select>
      </label>

      <label>
        <span>{t("questions.edit.explanation")}</span>
        <textarea value={explanation} maxLength={TEXT_MAX} rows={3} onChange={(e) => setExplanation(e.target.value)} />
      </label>

      <p className="notice">{note ?? t("questions.edit.stillDraft")}</p>
      {shown && reason && (
        <p role="alert" className="error">
          {t(`questions.edit.invalid.${reason}`)}
        </p>
      )}
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <div className="row wrap">
        <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
          {saveLabel ?? t("questions.edit.save")}
        </button>
        <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={onCancel}>
          {t("questions.edit.cancel")}
        </button>
      </div>
    </form>
  );
}
