import type { ReactElement } from "react";
import { matchPath } from "react-router-dom";
import type { Role } from "./auth/types";
import AccessPage from "./pages/AccessPage";
import AdminPage from "./pages/AdminPage";
import AssistantPage from "./pages/AssistantPage";
import AuditPage from "./pages/AuditPage";
import CatalogPage from "./pages/CatalogPage";
import CourseAdminDetailPage from "./pages/CourseAdminDetailPage";
import CourseAdminPage from "./pages/CourseAdminPage";
import CoursePage from "./pages/CoursePage";
import DashboardPage from "./pages/DashboardPage";
import DocumentsPage from "./pages/DocumentsPage";
import FinalTestPage from "./pages/FinalTestPage";
import GapsPage from "./pages/GapsPage";
import HomePage from "./pages/HomePage";
import ModuleTestPage from "./pages/ModuleTestPage";
import ModulePage from "./pages/ModulePage";
import PracticePage from "./pages/PracticePage";
import MedicalReviewPage from "./pages/MedicalReviewPage";
import QuestionQueuePage from "./pages/QuestionQueuePage";
import QuestionStatsPage from "./pages/QuestionStatsPage";
import ScenariosPage from "./pages/ScenariosPage";
import ReportsPage from "./pages/ReportsPage";
import ReviewQueuePage from "./pages/ReviewQueuePage";
import SearchPage from "./pages/SearchPage";
import StatusPage from "./pages/StatusPage";
import UploadPage from "./pages/UploadPage";
import type { IconName } from "./ui/Icon";

export interface AppRoute {
  path: string;
  /** i18n key of the navigation label */
  labelKey: string;
  icon: IconName;
  /** Roles that see the page and its navigation entry; "any" means every signed-in user. */
  roles: Role[] | "any";
  element: ReactElement;
  /** A tab in the learner's tab bar. */
  tab?: boolean;
  /** An entry in the left navigation of the desk layout. */
  desk?: boolean;
}

/**
 * One list drives the routes and both navigations. Add a page here and it appears for exactly
 * the roles named. Keep one line per page so parallel branches merge cleanly.
 */
export const routes: AppRoute[] = [
  { path: "/", labelKey: "nav.home", icon: "home", roles: "any", element: <HomePage />, tab: true },
  { path: "/courses", labelKey: "nav.courses", icon: "book", roles: ["learner"], element: <CatalogPage />, tab: true },
  { path: "/courses/:courseId", labelKey: "nav.course", icon: "book", roles: ["learner"], element: <CoursePage /> },
  { path: "/courses/:courseId/final-test", labelKey: "nav.finalTest", icon: "book", roles: ["learner"], element: <FinalTestPage /> },
  { path: "/modules/:moduleId", labelKey: "nav.module", icon: "book", roles: ["learner"], element: <ModulePage /> },
  { path: "/modules/:moduleId/test", labelKey: "nav.test", icon: "book", roles: ["learner"], element: <ModuleTestPage /> },
  { path: "/modules/:moduleId/practice", labelKey: "nav.practice", icon: "book", roles: ["learner"], element: <PracticePage /> },
  { path: "/courses/:courseId/practice", labelKey: "nav.practice", icon: "book", roles: ["learner"], element: <PracticePage /> },
  { path: "/scenarios", labelKey: "nav.scenarios", icon: "play", roles: ["learner"], element: <ScenariosPage /> },
  { path: "/dashboard", labelKey: "nav.dashboard", icon: "chart", roles: ["instructor"], element: <DashboardPage />, desk: true },
  { path: "/documents", labelKey: "nav.documents", icon: "inbox", roles: ["instructor", "content_owner"], element: <DocumentsPage />, desk: true },
  { path: "/search", labelKey: "nav.search", icon: "search", roles: ["learner", "instructor", "content_owner"], element: <SearchPage />, tab: true, desk: true },
  { path: "/assistant", labelKey: "nav.assistant", icon: "chat", roles: ["learner", "instructor", "content_owner"], element: <AssistantPage />, tab: true, desk: true },
  { path: "/documents/upload", labelKey: "nav.upload", icon: "inbox", roles: ["instructor", "content_owner"], element: <UploadPage /> },
  { path: "/admin/courses", labelKey: "nav.courseAdmin", icon: "layers", roles: ["instructor", "content_owner"], element: <CourseAdminPage />, desk: true },
  { path: "/admin/courses/:courseId", labelKey: "nav.courseAdmin", icon: "layers", roles: ["instructor", "content_owner"], element: <CourseAdminDetailPage /> },
  { path: "/questions", labelKey: "nav.questions", icon: "list", roles: ["content_owner"], element: <QuestionQueuePage />, desk: true },
  { path: "/medical-review", labelKey: "nav.medicalReview", icon: "shield", roles: ["medical_reviewer"], element: <MedicalReviewPage />, desk: true },
  { path: "/gaps", labelKey: "nav.gaps", icon: "search", roles: ["content_owner", "admin"], element: <GapsPage />, desk: true },
  { path: "/question-stats", labelKey: "nav.questionStats", icon: "chart", roles: ["instructor", "content_owner"], element: <QuestionStatsPage />, desk: true },
  { path: "/reviews", labelKey: "nav.reviews", icon: "inbox", roles: ["instructor"], element: <ReviewQueuePage />, desk: true },
  { path: "/reports", labelKey: "nav.reports", icon: "inbox", roles: ["content_owner"], element: <ReportsPage />, desk: true },
  { path: "/admin", labelKey: "nav.admin", icon: "shield", roles: ["admin"], element: <AdminPage />, desk: true },
  { path: "/audit", labelKey: "nav.audit", icon: "list", roles: ["admin"], element: <AuditPage />, desk: true },
  { path: "/access", labelKey: "nav.access", icon: "users", roles: ["admin"], element: <AccessPage />, desk: true },
  { path: "/status", labelKey: "nav.status", icon: "layers", roles: ["admin"], element: <StatusPage />, desk: true },
];

export function visibleTo(route: AppRoute, roles: Role[]): boolean {
  return route.roles === "any" || route.roles.some((role) => roles.includes(role));
}

/**
 * Where a sign-in lands (#188): the recorded path when it is a page of this app that the roles may
 * open, otherwise home. Only a path that matches a route above passes, so nothing leaves the app.
 */
export function landing(from: unknown, roles: Role[]): string {
  if (typeof from !== "string") return "/";
  const pathname = from.split("?")[0];
  const route = routes.find((candidate) => matchPath(candidate.path, pathname));
  return route && visibleTo(route, roles) ? from : "/";
}
