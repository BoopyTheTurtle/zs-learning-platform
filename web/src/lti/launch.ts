// Launched mode (#258, spec #216): a learning platform opened the app through an LTI 1.3 launch.
// The launch context lives in sessionStorage beside the token, so it dies with the tab and a
// reload stays in launched mode. A tab without it is the standalone app.
import { useSyncExternalStore } from "react";

/** The contract's `LtiTarget`: the page a launch opens. */
export interface LtiTarget {
  target:
    | "course"
    | "module"
    | "module_test"
    | "final_test"
    | "practice"
    | "assistant"
    | "search"
    | "review_queue"
    | "dashboard"
    | "course_admin";
  course_id?: string;
  module_id?: string;
}

/** The contract's `LtiLaunchContext`. It holds no name and no e-mail address. */
export interface LaunchContext {
  message_type: "LtiResourceLinkRequest" | "LtiDeepLinkingRequest";
  /** Null for a deep-linking request, which opens the content picker. */
  target: LtiTarget | null;
  locale: "lv" | "en";
  presentation: "frame" | "new_tab";
  group_id: string | null;
  deep_link: { deep_link_id: string; accept_multiple: boolean } | null;
}

/** The contract's `LtiSession`: a token response with the launch context. */
export interface LtiSession {
  access_token: string;
  expires_in: number;
  session_expires_in?: number;
  launch: LaunchContext;
}

const LAUNCH_KEY = "zs.launch";

function read(): LaunchContext | null {
  try {
    const raw = sessionStorage.getItem(LAUNCH_KEY);
    return raw ? (JSON.parse(raw) as LaunchContext) : null;
  } catch {
    return null;
  }
}

let current: LaunchContext | null = read();
const listeners = new Set<() => void>();

/** Enter launched mode with this context, or leave it with null. */
export function setLaunch(launch: LaunchContext | null): void {
  current = launch;
  try {
    if (launch) sessionStorage.setItem(LAUNCH_KEY, JSON.stringify(launch));
    else sessionStorage.removeItem(LAUNCH_KEY);
  } catch {
    // Storage blocked: launched mode lasts until the page reloads.
  }
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The launch context of this tab, or null in the standalone app. */
export function useLaunch(): LaunchContext | null {
  return useSyncExternalStore(subscribe, () => current);
}

/** The language of the stored launch, for the first paint after a reload. */
export function storedLaunchLocale(): "lv" | "en" | null {
  return current ? (current.locale === "en" ? "en" : "lv") : null;
}

/**
 * The page of a launch, or null when the launch has no page of its own: a deep-linking request,
 * which opens the content picker on the landing page (#259). Practice opens on one module, or
 * on the whole course. The target
 * grants nothing: the page and the server check the role as for any session.
 */
export function targetPath(launch: LaunchContext): string | null {
  const target = launch.target;
  if (!target) return null;
  switch (target.target) {
    case "course":
      return `/courses/${target.course_id}`;
    case "module":
      return `/modules/${target.module_id}`;
    case "module_test":
      return `/modules/${target.module_id}/test`;
    case "final_test":
      return `/courses/${target.course_id}/final-test`;
    case "practice":
      if (target.module_id) return `/modules/${target.module_id}/practice`;
      return target.course_id ? `/courses/${target.course_id}/practice` : null;
    case "assistant":
      return "/assistant";
    case "search":
      return "/search";
    case "review_queue":
      return "/reviews";
    case "dashboard":
      return "/dashboard";
    case "course_admin":
      return target.course_id ? `/admin/courses/${target.course_id}` : "/admin/courses";
    default:
      return null;
  }
}
