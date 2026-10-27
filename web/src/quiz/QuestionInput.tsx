import ChoiceInput from "./ChoiceInput";
import OrderInput from "./OrderInput";
import TapInput from "./TapInput";
import type { Answer, QuizQuestion } from "./types";

interface Props {
  question: QuizQuestion;
  answer: Answer | undefined;
  onChange: (answer: Answer) => void;
  disabled?: boolean;
}

/** The input for one question type. The server grades; this only collects the answer. */
export default function QuestionInput(props: Props) {
  switch (props.question.type) {
    case "order":
      return <OrderInput {...props} />;
    case "tap_on_picture":
      return <TapInput {...props} />;
    default:
      return <ChoiceInput {...props} />;
  }
}

/** An order question counts as answered from the start: its items already have a position. */
export function isAnswered(question: QuizQuestion, answer: Answer | undefined): boolean {
  return question.type === "order" || answer !== undefined;
}

/** What to send for a question: the order question's shown order if the learner never moved it. */
export function answerToSend(question: QuizQuestion, answer: Answer | undefined): Answer | undefined {
  if (question.type === "order" && !answer) return { order: question.options.map((o) => o.id) };
  return answer;
}
