import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { Answer, QuizQuestion } from "./types";

interface Props {
  question: QuizQuestion;
  answer: Answer | undefined;
  onChange: (answer: Answer) => void;
  disabled?: boolean;
}

/** Put items in order with up and down buttons: no dragging, so keyboard and touch both work. */
export default function OrderInput({ question, answer, onChange, disabled }: Props) {
  const { t } = useTranslation();
  const [announcement, setAnnouncement] = useState("");
  const order = answer && "order" in answer ? answer.order : question.options.map((o) => o.id);
  const textOf = (id: string) => question.options.find((o) => o.id === id)?.text ?? id;

  function move(index: number, by: -1 | 1) {
    const target = index + by;
    if (target < 0 || target >= order.length) return;
    const next = [...order];
    [next[index], next[target]] = [next[target], next[index]];
    onChange({ order: next });
    setAnnouncement(t("quiz.position", { item: textOf(order[index]), n: target + 1, total: order.length }));
  }

  return (
    <div>
      <p className="muted">{t("quiz.orderHint")}</p>
      <ol className="quiz-order">
        {order.map((id, index) => (
          <li key={id}>
            <span className="quiz-order-text">{textOf(id)}</span>
            <span className="quiz-order-buttons">
              <button
                type="button"
                className="quiz-secondary"
                disabled={disabled || index === 0}
                aria-label={t("quiz.moveUp", { item: textOf(id) })}
                onClick={() => move(index, -1)}
              >
                <span aria-hidden="true">↑</span>
              </button>
              <button
                type="button"
                className="quiz-secondary"
                disabled={disabled || index === order.length - 1}
                aria-label={t("quiz.moveDown", { item: textOf(id) })}
                onClick={() => move(index, 1)}
              >
                <span aria-hidden="true">↓</span>
              </button>
            </span>
          </li>
        ))}
      </ol>
      <p className="visually-hidden" role="status" aria-live="polite">
        {announcement}
      </p>
    </div>
  );
}
