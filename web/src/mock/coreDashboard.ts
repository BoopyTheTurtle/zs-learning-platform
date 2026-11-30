/**
 * Sample answers for the group dashboard and both recommendation outputs, used by the course mock
 * (core.ts). It stands in for `GET /v1/me/recommendations`, `GET /v1/groups/{id}/dashboard`, and
 * `GET /v1/learners/{id}/recommendations` of contracts/core.openapi.yaml, in their module-level
 * shape (ADR-0015). The numbers are invented and fixed: a test taken in the browser does not move
 * them. Group g-1 has the sample course and three learners; every other group has none.
 */
import type { CourseProgress, LocalizedText, ModuleProgress } from "../courses/types";
import type {
  DashboardLearner,
  GroupDashboard,
  InstructorRecommendation,
  LearnerRecommendation,
  ModuleRef,
} from "../dashboard/types";

interface SampleModule {
  id: string;
  course_id: string;
  position: number;
  title: LocalizedText;
  page_count: number;
  test_id: string;
}

interface SampleCourse {
  id: string;
  title: LocalizedText;
  modules: SampleModule[];
}

type Lang = "lv" | "en";

const GENERATED_AT = "2026-10-29T09:00:00Z";
const THRESHOLD = 2;
const TOPICS = {
  post: { lv: "Sardzes posteņa pieņemšana", en: "Taking over a guard post" },
  log: { lv: "Dežūras žurnāls", en: "The duty log" },
};

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
}

function ref(module: SampleModule, lang: Lang): ModuleRef {
  return { id: module.id, course_id: module.course_id, title: module.title[lang] };
}

function moduleProgress(module: SampleModule, done: boolean): ModuleProgress {
  return {
    module_id: module.id,
    position: module.position,
    title: module.title,
    status: done ? "completed" : "not_started",
    slides_viewed: done ? module.page_count : 0,
    slide_count: module.page_count,
    slides_complete: done,
    test: {
      test_id: module.test_id,
      pass_mark_percent: 80,
      attempts: done ? 1 : 0,
      best_score_percent: done ? 90 : null,
      last_score_percent: done ? 90 : null,
      passed: done,
      awaiting_review: false,
    },
    completed_at: done ? GENERATED_AT : null,
  };
}

/** The learner's first `completed` modules are done. */
function progress(course: SampleCourse, learnerId: string, completed: number): CourseProgress {
  return {
    course_id: course.id,
    learner_id: learnerId,
    modules: course.modules.map((module, index) => moduleProgress(module, index < completed)),
    final_test: null,
    modules_completed: completed,
    modules_total: course.modules.length,
    rule_complete: false,
  };
}

function weakTopic(key: keyof typeof TOPICS, module: SampleModule, lang: Lang, misses: number, answers: number) {
  const module_ = ref(module, lang);
  return { topic: key, title: TOPICS[key][lang], misses, answers, modules: [module_], recommended_module: module_ };
}

function learnerRecommendation(course: SampleCourse, lang: Lang): LearnerRecommendation {
  const weak = [weakTopic("post", course.modules[1], lang, 2, 3)];
  return {
    audience: "learner",
    effect: "suggestion_only",
    learner_id: "mock-learner",
    generated_at: GENERATED_AT,
    threshold: THRESHOLD,
    weak_topics: weak,
    review_modules: weak.map((topic) => topic.recommended_module),
    automatic_sequence_change: "off",
  };
}

const LEARNERS = [
  { id: "mock-learner-a1f4", completed: 2, answers: 12, misses: 3, weak: ["post"] as const, last: "2026-10-29T08:58:00Z" },
  { id: "mock-learner-k7q2", completed: 1, answers: 8, misses: 4, weak: ["post", "log"] as const, last: "2026-10-29T08:41:00Z" },
  { id: "mock-learner-z9m3", completed: 0, answers: 0, misses: 0, weak: [] as const, last: null },
];

function dashboard(groupId: string, course: SampleCourse, lang: Lang): GroupDashboard {
  if (groupId !== "g-1") {
    return {
      group: { id: groupId, label: groupId },
      generated_at: GENERATED_AT,
      courses: [],
      summary: { learners: 0, answers: 0, misses: 0, last_answer_at: null },
      weak_topics: [],
      most_missed: [],
      learners: [],
    };
  }
  const learners: DashboardLearner[] = LEARNERS.map((learner) => ({
    id: learner.id,
    modules_completed: learner.completed,
    modules_total: course.modules.length,
    courses: [progress(course, learner.id, learner.completed)],
    answers: learner.answers,
    misses: learner.misses,
    last_answer_at: learner.last,
    weak_topics: learner.weak.map((key) => TOPICS[key][lang]),
  }));
  return {
    group: { id: "g-1", label: "Grupa Alfa" },
    generated_at: new Date().toISOString(),
    courses: [{ id: course.id, title: course.title, modules_total: course.modules.length, has_final_test: false }],
    summary: { learners: learners.length, answers: 20, misses: 7, last_answer_at: "2026-10-29T08:58:00Z" },
    weak_topics: [
      { topic: "post", title: TOPICS.post[lang], learners: 2, misses: 5, answers: 8 },
      { topic: "log", title: TOPICS.log[lang], learners: 1, misses: 2, answers: 4 },
    ],
    most_missed: [
      {
        question_id: "b0000000-0000-4000-8000-000000000021",
        module: ref(course.modules[1], lang),
        text: lang === "en" ? "What does the guard check when taking over a post?" : "Ko sargs pārbauda, pieņemot posteni?",
        critical: true,
        answers: 4,
        misses: 3,
        miss_rate_percent: 75,
      },
      {
        question_id: "b0000000-0000-4000-8000-000000000011",
        module: ref(course.modules[0], lang),
        text: lang === "en" ? "When does the duty officer write in the log?" : "Kad dežurants izdara ierakstu žurnālā?",
        critical: false,
        answers: 4,
        misses: 2,
        miss_rate_percent: 50,
      },
    ],
    learners,
  };
}

function instructorRecommendation(learnerId: string, course: SampleCourse, lang: Lang): InstructorRecommendation | null {
  const learner = LEARNERS.find((item) => item.id === learnerId);
  if (!learner) return null;
  const flags = learner.weak.map((key) => {
    const topic = key === "post" ? weakTopic("post", course.modules[1], lang, 3, 4) : weakTopic("log", course.modules[0], lang, 2, 4);
    return { kind: "weak_topic" as const, ...topic, critical_misses: key === "post" ? 2 : 0 };
  });
  return {
    audience: "instructor",
    effect: "flag_for_review",
    learner_id: learnerId,
    generated_at: GENERATED_AT,
    threshold: THRESHOLD,
    flags,
    automatic_sequence_change: "off",
  };
}

/** Answers the dashboard and recommendation paths; null hands the request on. `rest` starts at `/v1/`. */
export function dashboardRoute(rest: string, method: string, lang: Lang, course: SampleCourse): Response | null {
  if (method !== "GET") return null;
  if (rest === "/v1/me/recommendations") return json(learnerRecommendation(course, lang));
  const group = rest.match(/^\/v1\/groups\/([^/]+)\/dashboard$/);
  if (group) return json(dashboard(decodeURIComponent(group[1]), course, lang));
  const learner = rest.match(/^\/v1\/learners\/([^/]+)\/recommendations$/);
  if (learner) {
    const body = instructorRecommendation(decodeURIComponent(learner[1]), course, lang);
    return body ? json(body) : new Response(JSON.stringify({ detail: "not found" }), { status: 404, headers: { "Content-Type": "application/json" } });
  }
  return null;
}
