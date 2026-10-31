// Shapes of the problem-report operations in contracts/core.openapi.yaml
// (POST/GET /v1/problem-reports, POST /v1/problem-reports/{id}/close).

/** What a reporter points at: a test question, or one page (slide) of a module. */
export type ReportTarget =
  | { type: "question"; questionId: string }
  | { type: "module_page"; moduleId: string; page: number };

export interface ProblemTargetWire {
  type: "question" | "module_page";
  question_id?: string;
  module_id?: string;
  page?: number;
}

export interface ProblemReport {
  id: string;
  target: ProblemTargetWire;
  course_id: string;
  module_id: string;
  /** The version of the question the reporter saw. */
  question_version: number | null;
  status: "open" | "closed";
  /** The reporter's identity is not part of the report (SEC-19). */
  reporter_role: "learner" | "instructor";
  note: string;
  created_at: string;
  closed_by: string | null;
  closed_at: string | null;
  owner_note: string | null;
}

export const NOTE_MAX = 1000;

export function toWire(target: ReportTarget): ProblemTargetWire {
  return target.type === "question"
    ? { type: "question", question_id: target.questionId }
    : { type: "module_page", module_id: target.moduleId, page: target.page };
}
