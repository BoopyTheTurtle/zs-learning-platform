import { useTranslation } from "react-i18next";
import AuthImage from "./AuthImage";
import type { Answer, QuizQuestion } from "./types";

interface Props {
  question: QuizQuestion;
  answer: Answer | undefined;
  onChange: (answer: Answer) => void;
  disabled?: boolean;
}

/**
 * Tap on a picture. Each tap area is a real button laid over the picture, so a keyboard user
 * tabs through the areas and a screen reader hears each label.
 */
export default function TapInput({ question, answer, onChange, disabled }: Props) {
  const { t } = useTranslation();
  const zone = answer && "zone" in answer ? answer.zone : null;
  const chosen = question.options.find((o) => o.id === zone);

  return (
    <div>
      <p className="muted">{t("quiz.tapHint")}</p>
      <div className="quiz-tap">
        {question.image && <AuthImage path={question.image.url} alt="" className="quiz-tap-image" />}
        {question.options.map(
          (option) =>
            option.area && (
              <button
                key={option.id}
                type="button"
                className={`quiz-zone${zone === option.id ? " selected" : ""}`}
                style={{
                  left: `${option.area.x}%`,
                  top: `${option.area.y}%`,
                  width: `${option.area.w}%`,
                  height: `${option.area.h}%`,
                }}
                aria-label={option.text}
                aria-pressed={zone === option.id}
                disabled={disabled}
                onClick={() => onChange({ zone: option.id })}
              />
            ),
        )}
      </div>
      <p role="status" aria-live="polite" className="muted">
        {chosen ? t("quiz.tapSelected", { label: chosen.text }) : t("quiz.tapNone")}
      </p>
    </div>
  );
}
