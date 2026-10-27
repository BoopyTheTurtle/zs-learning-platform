import { useTranslation } from "react-i18next";
import type { Answer, QuizQuestion } from "./types";

interface Props {
  question: QuizQuestion;
  answer: Answer | undefined;
  onChange: (answer: Answer) => void;
  disabled?: boolean;
}

/** Single choice and true/false: native radio buttons, so arrow keys and screen readers work. */
export default function ChoiceInput({ question, answer, onChange, disabled }: Props) {
  const { t } = useTranslation();
  const isTrueFalse = question.type === "true_false";
  const choices = isTrueFalse
    ? [
        { id: "true", text: t("quiz.true") },
        { id: "false", text: t("quiz.false") },
      ]
    : question.options;
  const selected =
    answer && "option" in answer ? answer.option : answer && "value" in answer ? String(answer.value) : null;

  return (
    <div className="quiz-choices">
      {choices.map((choice) => (
        <label key={choice.id} className={`quiz-choice${selected === choice.id ? " selected" : ""}`}>
          <input
            type="radio"
            name={question.id}
            value={choice.id}
            checked={selected === choice.id}
            disabled={disabled}
            onChange={() => onChange(isTrueFalse ? { value: choice.id === "true" } : { option: choice.id })}
          />
          <span>{choice.text}</span>
        </label>
      ))}
    </div>
  );
}
