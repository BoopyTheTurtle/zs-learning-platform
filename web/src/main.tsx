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
  // Sample data in the browser, for working on pages before the services have them. Off by default.
  // The core mock cites pages of the knowledge mock's documents, so it turns that one on too.
  const mocked = import.meta.env.MODE === "mock";
  const mockCore = mocked || import.meta.env.VITE_MOCK_CORE === "1";
  if (mocked || mockCore || import.meta.env.VITE_MOCK_KNOWLEDGE === "1") {
    (await import("./mock/knowledge")).installKnowledgeMock();
  }
  if (mockCore) (await import("./mock/core")).installCoreMock();
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      <App />
    </React.StrictMode>,
  );
}

void start();
