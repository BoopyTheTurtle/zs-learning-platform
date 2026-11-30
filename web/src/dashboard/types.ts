// Shapes of the dashboard and recommendation API (contracts/core.openapi.yaml).
import type { CourseProgress, LocalizedText } from "../courses/types";

/** A module of a database course, with its title in the requested language. */
export interface ModuleRef {
  id: string;
  course_id: string;
  title: string;
}

/** A published course assigned to the group. */
export interface DashboardCourse {
  id: string;
  title: LocalizedText;
  modules_total: number;
  has_final_test: boolean;
}

/** A topic on the weak list of at least one learner of the group. */
export interface GroupWeakTopic {
  topic: string;
  title: string;
  learners: number;
  misses: number;
  answers: number;
}

export interface DashboardLearner {
  id: string;
  modules_completed: number;
  modules_total: number;
  /** One per course of the dashboard's `courses`, in the same order. */
  courses: CourseProgress[];
  answers: number;
  misses: number;
  last_answer_at: string | null;
  /** Titles, never topic keys. */
  weak_topics: string[];
}

export interface MissedQuestion {
  question_id: string;
  module: ModuleRef;
  text: string;
  critical: boolean;
  answers: number;
  misses: number;
  miss_rate_percent: number;
}

export interface GroupDashboard {
  group: { id: string; label: string };
  generated_at: string;
  courses: DashboardCourse[];
  summary: { learners: number; answers: number; misses: number; last_answer_at: string | null };
  weak_topics: GroupWeakTopic[];
  most_missed: MissedQuestion[];
  learners: DashboardLearner[];
}

export interface WeakTopic {
  /** The key that groups answers. Show `title`, never this (#76). */
  topic: string;
  title: string;
  misses: number;
  answers: number;
  modules: ModuleRef[];
  /** The first of `modules`. A suggestion only. */
  recommended_module: ModuleRef;
}

/** Output 1: a suggestion for the learner. It changes nothing. */
export interface LearnerRecommendation {
  audience: "learner";
  effect: "suggestion_only";
  learner_id: string;
  generated_at: string;
  threshold: number;
  weak_topics: WeakTopic[];
  review_modules: ModuleRef[];
  automatic_sequence_change: "off";
}

export interface InstructorFlag {
  kind: "weak_topic";
  topic: string;
  title: string;
  misses: number;
  answers: number;
  critical_misses: number;
  modules: ModuleRef[];
  recommended_module: ModuleRef;
}

/** Output 2: a flag for the instructor, who decides. It changes nothing. */
export interface InstructorRecommendation {
  audience: "instructor";
  effect: "flag_for_review";
  learner_id: string;
  generated_at: string;
  threshold: number;
  flags: InstructorFlag[];
  automatic_sequence_change: "off";
}
