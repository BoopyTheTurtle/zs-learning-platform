// Shapes of GET /v1/courses (contracts/core.openapi.yaml): approved content only.

export interface LocalizedText {
  lv: string;
  en: string;
}

export interface LessonSummary {
  id: string;
  version: number;
  title: LocalizedText;
}

export interface Topic {
  id: string;
  title: LocalizedText;
  lessons: LessonSummary[];
}

export interface CourseModule {
  id: string;
  title: LocalizedText;
  topics: Topic[];
}

export interface Course {
  id: string;
  title: LocalizedText;
  safety_critical: boolean;
  modules: CourseModule[];
}

export interface CourseList {
  courses: Course[];
}
