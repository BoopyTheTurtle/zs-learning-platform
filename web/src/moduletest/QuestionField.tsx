import { useLayoutEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import type { Entry, TestQuestion } from "./types";

/** The limit of a written answer when core names none (the contract's default). */
const DEFAULT_MAX_CHARS = 6000;

interface Props {
  question: TestQuestion;
  index: number;
  total: number;
  entry: Entry | undefined;
  onChange: (entry: Entry) => void;
  disabled?: boolean;
}

/**
 * One question of the test: native radio buttons for single choice, checkboxes for "select all
 * that apply", a textarea for free text. The server grades; this only collects the answer. The
 * choice rows use the `quiz-choice` look of quiz.css. The textarea holds as many characters as
 * core's configuration allows, grows with the text, and shows a count (LRN-14).
 */
export default function QuestionField({ question, index, total, entry, onChange, disabled }: Props) {
  const { t } = useTranslation();
  const chosen = entry && "option_ids" in entry ? entry.option_ids : [];
  const hintId = `${question.id}-hint`;
  const countId = `${question.id}-count`;
  const max = question.answer_max_chars ?? DEFAULT_MAX_CHARS;
  const written = entry && "text" in entry ? entry.text : "";
  const box = useRef<HTMLTextAreaElement>(null);

  // The box grows with the text: no inner scrollbar on a phone.
  useLayoutEffect(() => {
    const area = box.current;
    if (!area) return;
    area.style.height = "auto";
    if (area.scrollHeight > 0) area.style.height = `${area.scrollHeight}px`;
  }, [written]);

  function toggle(id: string) {
    if (question.type === "single") onChange({ option_ids: [id] });
    else onChange({ option_ids: chosen.includes(id) ? chosen.filter((o) => o !== id) : [...chosen, id] });
  }

  return (
    <fieldset className="quiz-question" aria-describedby={hintId}>
      <legend>
        <span className="muted">{t("quiz.questionOf", { n: index + 1, total })}</span>
        <span className="quiz-text">{question.text}</span>
      </legend>
      <p id={hintId} className={question.type === "multi" ? "mt-hint mt-hint-multi" : "mt-hint"}>
        {t(`moduleTest.hint.${question.type}`, { max })}
      </p>
      {question.type === "free_text" ? (
        <>
          <label className="mt-sr" htmlFor={`${question.id}-text`}>
            {t("moduleTest.yourAnswer")}
          </label>
          <textarea
            id={`${question.id}-text`}
            ref={box}
            className="mt-answer-box"
            rows={6}
            maxLength={max}
            disabled={disabled}
            aria-describedby={`${hintId} ${countId}`}
            value={written}
            onChange={(event) => onChange({ text: event.target.value })}
          />
          <p id={countId} className="mt-count muted small">
            {t("moduleTest.answerCount", { used: written.length, max })}
          </p>
        </>
      ) : (
        <div className="quiz-choices">
          {question.options.map((option) => {
            const selected = chosen.includes(option.id);
            return (
              <label key={option.id} className={`quiz-choice${selected ? " selected" : ""}`}>
                <input
                  type={question.type === "single" ? "radio" : "checkbox"}
                  name={question.id}
                  value={option.id}
                  checked={selected}
                  disabled={disabled}
                  onChange={() => toggle(option.id)}
                />
                <span>{option.text}</span>
              </label>
            );
          })}
        </div>
      )}
    </fieldset>
  );
}
