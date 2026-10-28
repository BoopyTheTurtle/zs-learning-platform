import React from "react";
import ReactDOM from "react-dom/client";
// Bundled fonts: closed mode loads nothing from the internet.
import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import "./i18n";
import App from "./App";
import { initTheme } from "./ui/theme";

initTheme();

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
