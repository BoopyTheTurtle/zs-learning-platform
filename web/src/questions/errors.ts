import { ApiError } from "../auth/api";

/** The i18n key under `questions.error` for a failed queue operation. */
export function errorKey(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 409 && error.body?.code === "not_draft") return "notDraft";
    if (error.status === 409 && error.body?.code === "question_in_use") return "inUse";
    if (error.status === 409 && error.body?.code === "already_approved") return "alreadyApproved";
    if (error.status === 409 && error.body?.code === "same_approver") return "sameApprover";
    if (error.status === 409 && error.body?.code === "medical_review_not_required") return "medicalNotRequired";
    if (error.status === 404) return "gone";
    if (error.status === 403) return "forbidden";
    if (error.status === 422) return "invalid";
  }
  return "generic";
}
