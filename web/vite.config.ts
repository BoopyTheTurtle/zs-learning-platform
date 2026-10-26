import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Dev proxy: the browser talks to one origin; Vite forwards to the services.
// Inside compose the targets are service names; on the host they are localhost.
const core = process.env.CORE_URL ?? "http://localhost:8001";
const knowledge = process.env.KNOWLEDGE_URL ?? "http://localhost:8002";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api/core": { target: core, rewrite: (p) => p.replace(/^\/api\/core/, "") },
      "/api/knowledge": { target: knowledge, rewrite: (p) => p.replace(/^\/api\/knowledge/, "") },
    },
  },
});
