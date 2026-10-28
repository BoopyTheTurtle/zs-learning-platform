import type { ReactElement } from "react";
import type { Role } from "./auth/types";
import AssistantPage from "./pages/AssistantPage";
import DashboardPage from "./pages/DashboardPage";
import DocumentsPage from "./pages/DocumentsPage";
import GroupsPage from "./pages/GroupsPage";
import HomePage from "./pages/HomePage";
import LessonPage from "./pages/LessonPage";
import LessonTestPage from "./pages/LessonTestPage";
import ProgressPage from "./pages/ProgressPage";
import RecordPage from "./pages/RecordPage";
import ReviewPage from "./pages/ReviewPage";
import StatusPage from "./pages/StatusPage";
import UploadPage from "./pages/UploadPage";

export interface AppRoute {
  path: string;
  /** i18n key of the navigation label */
  labelKey: string;
  /** Roles that see the page and its navigation entry; "any" means every signed-in user. */
  roles: Role[] | "any";
  element: ReactElement;
  /** Set false for a page that exists but has no navigation entry. */
  nav?: boolean;
}

/**
 * One list drives both the routes and the navigation. Add a page here and it appears for
 * exactly the roles named. Keep one line per page so parallel branches merge cleanly.
 */
export const routes: AppRoute[] = [
  { path: "/", labelKey: "nav.home", roles: "any", element: <HomePage /> },
  { path: "/record", labelKey: "nav.record", roles: ["learner"], element: <RecordPage /> },
  { path: "/groups", labelKey: "nav.groups", roles: ["learner", "instructor", "admin"], element: <GroupsPage /> },
  { path: "/dashboard", labelKey: "nav.dashboard", roles: ["instructor", "admin"], element: <DashboardPage /> },
  { path: "/lessons/:lessonId", labelKey: "nav.lesson", roles: "any", element: <LessonPage />, nav: false },
  { path: "/progress", labelKey: "nav.progress", roles: ["learner"], element: <ProgressPage /> },
  { path: "/lessons/:lessonId/test", labelKey: "nav.test", roles: ["learner"], element: <LessonTestPage />, nav: false },
  { path: "/assistant", labelKey: "nav.assistant", roles: "any", element: <AssistantPage /> },
  { path: "/documents", labelKey: "nav.documents", roles: ["instructor", "content_owner", "admin"], element: <DocumentsPage /> },
  { path: "/documents/upload", labelKey: "nav.upload", roles: ["instructor", "content_owner"], element: <UploadPage /> },
  { path: "/documents/review/:versionId", labelKey: "nav.review", roles: ["content_owner", "admin"], element: <ReviewPage />, nav: false },
  { path: "/status", labelKey: "nav.status", roles: ["admin"], element: <StatusPage /> },
];

export function visibleTo(route: AppRoute, roles: Role[]): boolean {
  return route.roles === "any" || route.roles.some((role) => roles.includes(role));
}
