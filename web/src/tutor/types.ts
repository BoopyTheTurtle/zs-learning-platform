import type { AnswerResult } from "../knowledge/types";

/** Shapes of the tutor operations in contracts/core.openapi.yaml (#229). */
export interface TutorTurn {
  id: string;
  conversation_id: string;
  created_at: string;
  question: string;
  context: { answer_id?: string; module_id?: string; page?: number } | null;
  module_id: string | null;
  answer: AnswerResult;
}

export interface TutorConversation {
  id: string;
  learner_id: string;
  created_at: string;
  updated_at: string;
  turn_count: number;
  module_id: string | null;
  turns: TutorTurn[];
}
