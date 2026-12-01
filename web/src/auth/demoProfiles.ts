import type { Role } from "./types";

/**
 * The seeded demo accounts (services/core/app/seed.py), listed by access type for the dev sign-in
 * screen. Only login handles and role labels live here. The password comes from the developer's
 * own `web/.env.local` (VITE_DEMO_PASSWORD, the value of DEV_USER_PASSWORD); without it the
 * button fills in the handle and the person types the password.
 */
export interface DemoProfile {
  username: string;
  /** i18n key of a short description of what this account shows */
  noteKey: string;
}

export interface DemoGroup {
  role: Role;
  profiles: DemoProfile[];
}

export const DEMO_GROUPS: DemoGroup[] = [
  {
    role: "learner",
    profiles: [
      { username: "learner1", noteKey: "demo.learner1" },
      { username: "learner2", noteKey: "demo.learner2" },
      { username: "learner3", noteKey: "demo.learner3" },
      { username: "learner4", noteKey: "demo.learner4" },
    ],
  },
  {
    role: "instructor",
    profiles: [
      { username: "instructor1", noteKey: "demo.instructor1" },
      { username: "instructor2", noteKey: "demo.instructor2" },
    ],
  },
  { role: "content_owner", profiles: [{ username: "owner1", noteKey: "demo.owner1" }] },
  { role: "admin", profiles: [{ username: "admin1", noteKey: "demo.admin1" }] },
  { role: "medical_reviewer", profiles: [{ username: "medic1", noteKey: "demo.medic1" }] },
];

/** True on the dev server, or on a build made for the demo with VITE_DEMO_PROFILES=1. */
export const DEMO_PROFILES_ENABLED = import.meta.env.DEV || import.meta.env.VITE_DEMO_PROFILES === "1";

export const DEMO_PASSWORD: string | undefined = import.meta.env.VITE_DEMO_PASSWORD || undefined;
