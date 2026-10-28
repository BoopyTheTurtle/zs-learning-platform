/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** "1" shows the demo profile list on a production build. The dev server always shows it. */
  readonly VITE_DEMO_PROFILES?: string;
  /** The dev identity provider's shared password (DEV_USER_PASSWORD). Set it in `web/.env.local`, never in git. */
  readonly VITE_DEMO_PASSWORD?: string;
}
