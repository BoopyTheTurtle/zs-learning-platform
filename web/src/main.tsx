import React from "react";
import ReactDOM from "react-dom/client";
// Bundled fonts: closed mode loads nothing from the internet.
import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import "./i18n";
import App from "./App";
import { initTheme } from "./ui/theme";

initTheme();

async function start() {
  // Sample data in the browser, for working on pages before the services have it. Off by default.
  // The course mock needs the sign-in and slide images of the knowledge mock, so it turns that on too.
  const mockCore = import.meta.env.VITE_MOCK_CORE === "1" || import.meta.env.MODE === "mock";
  if (mockCore) {
    (await import("./mock/core")).installCoreMock();
    (await import("./mock/questions")).installQuestionsMock();
    (await import("./mock/courseAdmin")).installCourseAdminMock();
  }
  if (mockCore || import.meta.env.VITE_MOCK_KNOWLEDGE === "1") {
    (await import("./mock/knowledge")).installKnowledgeMock();
  }
  // Sample problem reports; the sign-in comes from the knowledge mock, which this switch turns on too.
  const mockReports = import.meta.env.VITE_MOCK_REPORTS === "1" || import.meta.env.MODE === "mock";
  if (mockReports) {
    if (import.meta.env.VITE_MOCK_KNOWLEDGE !== "1" && import.meta.env.MODE !== "mock") {
      (await import("./mock/knowledge")).installKnowledgeMock();
    }
    (await import("./mock/reports")).installReportsMock();
  }
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      <App />
    </React.StrictMode>,
  );
}

void start();
