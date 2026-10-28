// Shapes of the dashboard and recommendation API (contracts/core.openapi.yaml).

export interface LessonRef {
  id: string;
  title: string;
}

export interface DashboardLearner {
  id: string;
  lessons_passed: number;
  lessons_total: number;
  answers: number;
  misses: number;
  last_answer_at: string | null;
  weak_topics: string[];
}

export interface MissedQuestion {
  question_id: string;
  lesson_id: string;
  text: string;
  critical: boolean;
  answers: number;
  misses: number;
  miss_rate_percent: number;
}

export interface GroupDashboard {
  group: { id: string; label: string };
  generated_at: string;
  summary: { learners: number; answers: number; misses: number; last_answer_at: string | null };
  most_missed: MissedQuestion[];
  learners: DashboardLearner[];
}

export interface WeakTopic {
  topic: string;
  misses: number;
  answers: number;
  lessons: LessonRef[];
}

/** Output 1: a suggestion for the learner. It changes nothing. */
export interface LearnerRecommendation {
  audience: "learner";
  effect: "suggestion_only";
  threshold: number;
  weak_topics: WeakTopic[];
  review_lessons: LessonRef[];
}

export interface InstructorFlag {
  kind: "weak_topic";
  topic: string;
  misses: number;
  answers: number;
  critical_misses: number;
  lessons: LessonRef[];
}

/** Output 2: a flag for the instructor, who decides. It changes nothing. */
export interface InstructorRecommendation {
  audience: "instructor";
  effect: "flag_for_review";
  learner_id: string;
  threshold: number;
  flags: InstructorFlag[];
}
