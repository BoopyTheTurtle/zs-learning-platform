import { ApiError } from "../auth/api";
import type { Module } from "../courses/types";
import type { Doc } from "../knowledge/types";
import type { Question } from "../questions/types";
import type { Counts } from "./types";

export function countQuestions(questions: Question[]): Counts {
  return {
    draft: questions.filter((q) => q.status === "draft").length,
    approved: questions.filter((q) => q.status === "approved").length,
  };
}

/**
 * Whether core lets the caller change the course (#305): a content owner changes any course, an
 * instructor only one they own. A course without `owner_id` comes from a core before #305, which
 * let every instructor change it.
 */
export function mayChange(course: { owner_id?: string }, sub: string | undefined, isInstructor: boolean, isContentOwner: boolean): boolean {
  if (isContentOwner) return true;
  return isInstructor && (course.owner_id === undefined || course.owner_id === sub);
}

/**
 * The modules core would name when it refuses publication: those without an approved question
 * (`POST /v1/proposals`, kind `course_publication`, answers 422). Modules whose counts have not
 * loaded yet are left out, so the page never blames a module it has not looked at.
 */
export function modulesLackingApproval(modules: Module[], counts: Record<string, Counts>): Module[] {
  return modules.filter((m) => counts[m.id] !== undefined && counts[m.id].approved === 0);
}

/** Core's limit on a module's learning outcomes (`ModuleWrite.outcomes`). */
export const OUTCOMES_MAX = 600;

/**
 * The page range typed in two fields (#241): null when both are empty (the whole document),
 * "bad" when one is empty or the pair is not a whole-number range, else the pair for the request.
 * Core checks the last page against the document and has the last word.
 */
export function pageRange(first: string, last: string): { first_page: number; last_page: number } | "bad" | null {
  if (first.trim() === "" && last.trim() === "") return null;
  const a = Number(first);
  const b = Number(last);
  if (first.trim() === "" || last.trim() === "" || !Number.isInteger(a) || !Number.isInteger(b) || a < 1 || b < a) return "bad";
  return { first_page: a, last_page: b };
}

/**
 * A document a module may link to: its newest version is the current one. Core resolves the link
 * the same way (`published`, or `approved` from before ADR-0016) and has the last word.
 */
export function linkable(doc: Doc): boolean {
  return doc.latest_version.status === "published" || doc.latest_version.status === "approved";
}

/** The i18n key under `courseAdmin.error` for the error code of a failed drafting job (#242). */
export function jobErrorKey(code: string): string {
  if (code === "ai_disabled") return "aiDisabled";
  if (code === "ai_unavailable") return "aiUnavailable";
  if (code === "interrupted") return "draftInterrupted";
  if (code === "unknown_document") return "unknownDocument";
  if (code === "deck_not_readable") return "deckNotReadable";
  if (code === "deck_empty") return "deckEmpty";
  return "generic";
}

/** The i18n key under `courseAdmin.error` for a failed operation. */
export function errorKey(error: unknown): string {
  if (error instanceof ApiError) {
    const code = error.body?.code;
    if (error.status === 503 && code === "ai_disabled") return "aiDisabled";
    if (error.status === 503 && code === "ai_unavailable") return "aiUnavailable";
    if (error.status === 409 && code === "drafting_in_progress") return "draftingInProgress";
    if (error.status === 409 && code === "already_proposed") return "alreadyProposed";
    if (error.status === 409 && code === "course_published") return "published";
    if (error.status === 409 && code === "not_published") return "notPublished";
    if (error.status === 409 && code === "not_draft") return "notDraft";
    if (error.status === 409 && code === "has_attempts") return "hasAttempts";
    if (error.status === 409 && code === "knowledge_unavailable") return "knowledgeUnavailable";
    if (error.status === 422 && code === "unknown_document") return "unknownDocument";
    if (error.status === 403 && code === "deck_not_readable") return "deckNotReadable";
    if (error.status === 422 && code === "deck_empty") return "deckEmpty";
    if (error.status === 403 && code === "not_course_owner") return "notOwner";
    if (error.status === 403) return "forbidden";
    if (error.status === 404) return "gone";
    if (error.status === 422) {
      const detail = error.body?.detail ?? "";
      if (/approved question/.test(detail)) return "incomplete";
      if (/no modules/.test(detail)) return "noModules";
      if (/group/.test(detail)) return "badGroup";
      return "invalid";
    }
  }
  return "generic";
}

/** Core's own words for a refusal it explains (409, 422, 503), shown beside ours. */
export function coreDetail(error: unknown): string | null {
  if (error instanceof ApiError && [409, 422, 503].includes(error.status)) {
    return typeof error.body?.detail === "string" ? error.body.detail : null;
  }
  return null;
}
