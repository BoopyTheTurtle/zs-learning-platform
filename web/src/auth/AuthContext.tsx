import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { ReactNode } from "react";
import { ApiError, KNOWLEDGE, request, requestBlob } from "./api";
import type { Role, User } from "./types";

// The token lives in sessionStorage: it dies with the tab and never reaches localStorage.
const TOKEN_KEY = "zs.token";

function readToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

function writeToken(token: string | null): void {
  try {
    if (token) sessionStorage.setItem(TOKEN_KEY, token);
    else sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    // Storage blocked: the session lasts until the page reloads.
  }
}

type Status = "loading" | "anonymous" | "authenticated";

interface Auth {
  status: Status;
  user: User | null;
  /** True after a session ended on its own, until the next sign-in or sign-out; the sign-in page says so. */
  sessionEnded: boolean;
  hasRole: (...roles: Role[]) => boolean;
  login: (username: string, password: string) => Promise<void>;
  /** Keep a session that core issued by another road (an LTI launch, #258), as a sign-in is kept. */
  adopt: (issued: TokenResponse) => Promise<void>;
  logout: () => void;
  /** GET a core path with the bearer token. A 401 ends the session; a stale token is refreshed once and the call retried. */
  get: <T>(path: string) => Promise<T>;
  /** POST a JSON body to a core path with the bearer token. A 401 ends the session; a stale token is refreshed once and the call retried. */
  post: <T>(path: string, body?: unknown) => Promise<T>;
  /** PUT a JSON body to a core path with the bearer token. A 401 ends the session; a stale token is refreshed once and the call retried. */
  put: <T>(path: string, body: unknown) => Promise<T>;
  /** PATCH a JSON body to a core path with the bearer token. A 401 ends the session; a stale token is refreshed once and the call retried. */
  patch: <T>(path: string, body: unknown) => Promise<T>;
  /** DELETE a core path with the bearer token. A 401 ends the session; a stale token is refreshed once and the call retried. */
  del: (path: string) => Promise<void>;
  /** GET a file (a picture) from core with the bearer token. */
  getBlob: (path: string) => Promise<Blob>;
  /** Call the knowledge service with the bearer token. A 401 ends the session; a stale token is refreshed once and the call retried. */
  knowledge: <T>(path: string, init?: RequestInit) => Promise<T>;
  /** GET a file from the knowledge service (the original of a version) with the bearer token. */
  knowledgeBlob: (path: string) => Promise<Blob>;
}

const AuthContext = createContext<Auth | null>(null);

interface TokenResponse {
  access_token: string;
  expires_in: number;
  /** Seconds until core's maximum session length ends; absent when the service enforces none. */
  session_expires_in?: number;
}

// Renewal (#173): the provider renews the token at three quarters of its lifetime and retries one
// failed renewal shortly after. Core alone decides how long a session may last.
const RENEW_AT = 0.75;
const RETRY_MS = 10_000;
/** Core's code for a token issued before the user's access changed (#251). */
const STALE = "token_stale";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>("loading");
  const [user, setUser] = useState<User | null>(null);
  const [sessionEnded, setSessionEnded] = useState(false);
  const token = useRef<string | null>(readToken());
  const expiry = useRef<number | undefined>(undefined);
  const renewal = useRef<number | undefined>(undefined);
  /** When the token dies and when its renewal is due, in epoch milliseconds; unset before the first token response. */
  const expiresAt = useRef<number | undefined>(undefined);
  const renewDue = useRef<number | undefined>(undefined);
  const renewing = useRef(false);
  const refreshing = useRef<Promise<boolean> | null>(null);
  /** True once `/v1/me` answered for this session. */
  const known = useRef(false);
  const renewLater = useRef<(retry: boolean) => void>(() => {});

  const logout = useCallback(() => {
    window.clearTimeout(expiry.current);
    window.clearTimeout(renewal.current);
    expiresAt.current = undefined;
    renewDue.current = undefined;
    known.current = false;
    token.current = null;
    writeToken(null);
    setUser(null);
    setStatus("anonymous");
    setSessionEnded(false);
  }, []);

  /** The session ended on its own (#188): sign out, and let the sign-in page say why. */
  const end = useCallback(() => {
    logout();
    setSessionEnded(true);
  }, [logout]);

  /** Read the user from core. `fresh` marks the call that follows a sign-in, where no session ends. */
  const loadUser = useCallback(
    async (fresh = false) => {
      const sent = token.current;
      try {
        const me = await request<User>("/v1/me", {}, sent);
        if (token.current !== sent) return; // signed out meanwhile
        known.current = true;
        setUser(me);
        setStatus("authenticated");
      } catch (error) {
        if (token.current !== sent) return;
        // After a renewal the person on screen stays through a brief gap; a 401 always ends the session.
        if (
          !known.current ||
          (error instanceof ApiError && error.status === 401)
        ) {
          if (fresh) logout();
          else end();
        }
      }
    },
    [end, logout],
  );

  /** Keep a token response and schedule its renewal and its end. */
  const keep = useCallback(
    (issued: TokenResponse) => {
      // Core never lets a token outlive the maximum session length. A token that reaches that
      // length is the last one: no renewal can extend it, so the session ends with it, without a 401.
      const last =
        issued.session_expires_in !== undefined &&
        issued.session_expires_in <= issued.expires_in;
      const life =
        Math.min(issued.expires_in, issued.session_expires_in ?? Infinity) *
        1000;
      token.current = issued.access_token;
      writeToken(issued.access_token);
      window.clearTimeout(expiry.current);
      window.clearTimeout(renewal.current);
      expiresAt.current = Date.now() + life;
      renewDue.current = last ? undefined : Date.now() + life * RENEW_AT;
      expiry.current = window.setTimeout(end, life);
      if (!last)
        renewal.current = window.setTimeout(
          () => renewLater.current(true),
          life * RENEW_AT,
        );
    },
    [end],
  );

  /** Exchange the token for a new one, then reload the user so a changed role takes effect. */
  const renew = useCallback(
    async (retry: boolean) => {
      const sent = token.current;
      if (!sent || renewing.current) return;
      renewing.current = true;
      window.clearTimeout(renewal.current);
      let issued: TokenResponse | null = null;
      let refused = false;
      try {
        issued = await request<TokenResponse>(
          "/v1/auth/refresh",
          { method: "POST" },
          sent,
        );
      } catch (error) {
        refused = error instanceof ApiError && error.status === 401;
      } finally {
        renewing.current = false;
      }
      // Sign-out while core answered: the answer belongs to a session that is gone.
      if (token.current !== sent) return;
      if (issued) {
        keep(issued);
        await loadUser();
        return;
      }
      // A stored token has no known expiry until its first renewal; it counts as alive for one retry.
      const left =
        expiresAt.current === undefined
          ? RETRY_MS
          : expiresAt.current - Date.now();
      if (refused) end();
      else if (retry && left > 0) {
        renewal.current = window.setTimeout(
          () => renewLater.current(false),
          Math.min(RETRY_MS, left / 2),
        );
      } else if (expiresAt.current === undefined) end();
      // Otherwise the token lives on and the session ends when it expires.
    },
    [end, keep, loadUser],
  );
  renewLater.current = (retry) => void renew(retry);

  // On start a stored token is renewed at once: that checks it and sets the schedule again.
  useEffect(() => {
    if (token.current) void renew(true);
    else setStatus("anonymous");
  }, [renew]);

  // Timers stall while a tab is hidden or the machine sleeps; catch up when the tab shows again.
  useEffect(() => {
    const wake = () => {
      if (document.visibilityState !== "visible") return;
      if (renewDue.current !== undefined) {
        if (Date.now() >= renewDue.current) void renew(true);
      } else if (
        expiresAt.current !== undefined &&
        Date.now() >= expiresAt.current
      )
        end(); // the last token died
    };
    document.addEventListener("visibilitychange", wake);
    return () => document.removeEventListener("visibilitychange", wake);
  }, [end, renew]);

  useEffect(
    () => () => {
      window.clearTimeout(expiry.current);
      window.clearTimeout(renewal.current);
    },
    [],
  );

  /**
   * Refresh after a `token_stale` answer. Calls that go stale together share one refresh. True when
   * a new token is in place; false (and the session ends) when core refuses or cannot be reached.
   */
  const refreshNow = useCallback(
    (sent: string | null): Promise<boolean> => {
      if (refreshing.current) return refreshing.current;
      const run = (async () => {
        try {
          const issued = await request<TokenResponse>(
            "/v1/auth/refresh",
            { method: "POST" },
            sent,
          );
          if (token.current !== sent) return token.current !== null; // signed out or replaced meanwhile
          keep(issued);
          void loadUser(); // a changed role or clearance takes effect
          return true;
        } catch {
          if (token.current === sent) end();
          return false;
        } finally {
          refreshing.current = null;
        }
      })();
      refreshing.current = run;
      return run;
    },
    [end, keep, loadUser],
  );

  const login = useCallback(
    async (username: string, password: string) => {
      const issued = await request<TokenResponse>("/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
      keep(issued);
      setSessionEnded(false);
      await loadUser(true);
    },
    [keep, loadUser],
  );

  const adopt = useCallback(
    async (issued: TokenResponse) => {
      keep(issued);
      setSessionEnded(false);
      await loadUser(true);
    },
    [keep, loadUser],
  );

  /**
   * Run a call with the current token. On a 401 `token_stale` (access changed after the token was
   * issued, #322) refresh once and retry once; a second stale answer or a failed refresh ends the
   * session. Any other 401 ends it at once.
   */
  const guarded = useCallback(
    async <T,>(call: (bearer: string | null) => Promise<T>): Promise<T> => {
      let sent = token.current;
      for (let attempt = 0; ; attempt += 1) {
        try {
          return await call(sent);
        } catch (error) {
          if (!(error instanceof ApiError) || error.status !== 401) throw error;
          if (attempt === 0 && error.body?.code === STALE && token.current) {
            // Another call may have refreshed already; otherwise refresh now, sharing one request.
            if (token.current !== sent || (await refreshNow(sent))) {
              sent = token.current;
              continue;
            }
          }
          end();
          throw error;
        }
      }
    },
    [end, refreshNow],
  );

  const get = useCallback(
    <T,>(path: string) => guarded((bearer) => request<T>(path, {}, bearer)),
    [guarded],
  );

  const post = useCallback(
    <T,>(path: string, body: unknown = {}) =>
      guarded((bearer) =>
        request<T>(
          path,
          { method: "POST", body: JSON.stringify(body) },
          bearer,
        ),
      ),
    [guarded],
  );

  const put = useCallback(
    <T,>(path: string, body: unknown) =>
      guarded((bearer) =>
        request<T>(path, { method: "PUT", body: JSON.stringify(body) }, bearer),
      ),
    [guarded],
  );

  const patch = useCallback(
    <T,>(path: string, body: unknown) =>
      guarded((bearer) =>
        request<T>(
          path,
          { method: "PATCH", body: JSON.stringify(body) },
          bearer,
        ),
      ),
    [guarded],
  );

  const del = useCallback(
    (path: string) =>
      guarded((bearer) => request<void>(path, { method: "DELETE" }, bearer)),
    [guarded],
  );

  const getBlob = useCallback(
    (path: string) => guarded((bearer) => requestBlob(path, bearer)),
    [guarded],
  );

  const knowledge = useCallback(
    <T,>(path: string, init: RequestInit = {}) =>
      guarded((bearer) => request<T>(path, init, bearer, KNOWLEDGE)),
    [guarded],
  );

  const knowledgeBlob = useCallback(
    (path: string) => guarded((bearer) => requestBlob(path, bearer, KNOWLEDGE)),
    [guarded],
  );

  const value = useMemo<Auth>(
    () => ({
      status,
      user,
      sessionEnded,
      hasRole: (...roles) => roles.some((role) => user?.roles.includes(role)),
      login,
      adopt,
      logout,
      get,
      post,
      put,
      patch,
      del,
      getBlob,
      knowledge,
      knowledgeBlob,
    }),
    [
      status,
      user,
      sessionEnded,
      login,
      adopt,
      logout,
      get,
      post,
      put,
      patch,
      del,
      getBlob,
      knowledge,
      knowledgeBlob,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): Auth {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("useAuth needs an AuthProvider");
  return auth;
}
