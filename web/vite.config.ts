import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Dev proxy, for `npm run dev` on the host: the browser talks to one origin; Vite forwards to
// the services on localhost. The web image serves the same routes from nginx/default.conf.template;
// change both together.
const core = process.env.CORE_URL ?? "http://localhost:8001";
const knowledge = process.env.KNOWLEDGE_URL ?? "http://localhost:8002";
const gateway = process.env.GATEWAY_URL ?? "http://localhost:8003";

export default defineConfig({
  plugins: [react()],
  test: { environment: "jsdom", include: ["src/**/*.test.{ts,tsx}"], restoreMocks: true },
  server: {
    port: 5173,
    proxy: {
      "/api/core": { target: core, rewrite: (p) => p.replace(/^\/api\/core/, "") },
      "/api/knowledge": { target: knowledge, rewrite: (p) => p.replace(/^\/api\/knowledge/, "") },
      // Health only: browsers never talk to the model gateway, but the status page may ask if it is up.
      "/api/gateway/health": { target: gateway, rewrite: () => "/health" },
    },
  },
});
