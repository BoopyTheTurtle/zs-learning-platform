export const ROLES = ["learner", "instructor", "content_owner", "admin"] as const;
export type Role = (typeof ROLES)[number];

export type Clearance = "public" | "internal" | "restricted";

/** What `GET /v1/me` returns: the server's reading of the bearer token. */
export interface User {
  sub: string; // pseudonymous ID
  roles: Role[];
  clearance: Clearance;
}

export interface Group {
  id: string;
  label: string;
  member_role: "learner" | "instructor" | null;
}

export interface LearnerRef {
  id: string;
}

export interface Learner {
  id: string;
  groups: { id: string; label: string }[];
}
