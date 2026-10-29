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
  // Sample data in the browser, for working on the search page before the services have it. Off by default.
  if (import.meta.env.VITE_MOCK_KNOWLEDGE === "1" || import.meta.env.MODE === "mock") {
    (await import("./mock/knowledge")).installKnowledgeMock();
  }
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      <App />
    </React.StrictMode>,
  );
}

void start();
