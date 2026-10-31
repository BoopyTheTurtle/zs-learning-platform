import { useTranslation } from "react-i18next";
import type { Entry, TestQuestion } from "./types";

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
 * choice rows reuse the `quiz-choice` look of the lesson test.
 */
export default function QuestionField({ question, index, total, entry, onChange, disabled }: Props) {
  const { t } = useTranslation();
  const chosen = entry && "option_ids" in entry ? entry.option_ids : [];
  const hintId = `${question.id}-hint`;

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
        {t(`moduleTest.hint.${question.type}`)}
      </p>
      {question.type === "free_text" ? (
        <>
          <label className="mt-sr" htmlFor={`${question.id}-text`}>
            {t("moduleTest.yourAnswer")}
          </label>
          <textarea
            id={`${question.id}-text`}
            rows={4}
            maxLength={2000}
            disabled={disabled}
            value={entry && "text" in entry ? entry.text : ""}
            onChange={(event) => onChange({ text: event.target.value })}
          />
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
