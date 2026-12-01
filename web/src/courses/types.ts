// Shapes of the course operations in contracts/core.openapi.yaml (GET /v1/catalog/courses,
// /v1/courses/{id}, /v1/modules/{id}, PUT /v1/modules/{id}/viewed-slides/{page}, GET /v1/courses/{id}/progress).

export interface LocalizedText {
  lv: string;
  en: string;
}

export interface CourseSummary {
  id: string;
  title: LocalizedText;
  safety_critical: boolean;
  status: "draft" | "published";
  module_count: number;
  group_ids: string[];
  owner_id?: string;
  updated_at: string;
}

export interface Module {
  id: string;
  course_id: string;
  /** Counts from 1 and may skip a number when the course lacks that module. */
  position: number;
  title: LocalizedText;
  /** What the learner will know or do after the module; up to 600 characters. */
  outcomes?: string | null;
  document_id: string;
  version_id: string;
  page_count: number | null;
  /** The pages the module covers (#241); both null means the whole document. */
  first_page?: number | null;
  last_page?: number | null;
  test_id: string;
}

export interface Course {
  id: string;
  title: LocalizedText;
  description?: LocalizedText | null;
  safety_critical: boolean;
  medical_review: "not_performed" | "approved";
  status: "draft" | "published";
  group_ids: string[];
  /** In learning order. */
  modules: Module[];
  final_test_id: string | null;
  /** The instructor who, besides content owners, changes the course (#305). */
  owner_id?: string;
}

export interface ModuleTestProgress {
  test_id: string;
  pass_mark_percent: number;
  attempts: number;
  best_score_percent: number | null;
  last_score_percent: number | null;
  passed: boolean;
  awaiting_review: boolean;
}

export interface ModuleProgress {
  module_id: string;
  position: number;
  title: LocalizedText;
  status: "not_started" | "in_progress" | "completed";
  slides_viewed: number;
  slide_count: number | null;
  slides_complete: boolean;
  test: ModuleTestProgress;
  completed_at: string | null;
}

export interface FinalTestProgress {
  test_id: string;
  state: "locked" | "open" | "passed" | "exhausted";
  attempts_used: number;
  max_attempts: number | null;
  best_score_percent: number | null;
}

/** A learner's practice level in one course and where it comes from (contract: LearnerLevel). */
export interface LearnerLevel {
  course_id: string;
  learner_id: string;
  level: number;
  source: "default" | "rule" | "learner" | "instructor" | "group_floor";
  own_level: number;
  instructor_level: number | null;
  instructor_set_by: string | null;
  group_floor: number | null;
  locked: boolean;
  updated_at: string | null;
}

/** The practice level floor of a group in a course (contract: GroupLevelFloor). */
export interface GroupLevelFloor {
  group_id: string;
  course_id: string;
  level: number | null;
  set_by: string | null;
  set_at: string | null;
}

export interface CourseProgress {
  course_id: string;
  learner_id: string;
  modules: ModuleProgress[];
  /** Null when the course has no final test. */
  final_test: FinalTestProgress | null;
  modules_completed: number;
  modules_total: number;
  rule_complete: boolean;
}

/** `ModuleSummaryView`: the approved summary and key terms of a module, in the asked language (#243). */
export interface ModuleSummaryView {
  module_id: string;
  version: number;
  approved_at: string;
  sentences: { text: string | null; quote: string; source: { page: number } }[];
  terms: { term: string; definition: string | null; quote: string; source: { page: number } }[];
}
