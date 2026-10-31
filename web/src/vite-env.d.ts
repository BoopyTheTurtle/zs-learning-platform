/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** "1" shows the demo profile list on a production build. The dev server always shows it. */
  readonly VITE_DEMO_PROFILES?: string;
  /** The dev identity provider's shared password (DEV_USER_PASSWORD). Set it in `web/.env.local`, never in git. */
  /** "1" (or `--mode mock`, `npm run dev:mock`) answers sign-in, search, pages, and answers from sample data in the browser. Off by default. */
  readonly VITE_MOCK_KNOWLEDGE?: string;
  /** "1" (or `--mode mock`) answers problem reports (filing, the owner's queue, closing) from sample data in the browser. It also turns on the knowledge mock. Off by default. */
  readonly VITE_MOCK_REPORTS?: string;
  /** "1" (or `--mode mock`) answers the course catalog, course, module, progress, and draft-question queue calls from sample data in the browser, and turns on the knowledge mock it needs. Off by default. */
  readonly VITE_MOCK_CORE?: string;
  readonly VITE_DEMO_PASSWORD?: string;
}
