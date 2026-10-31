import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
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
  hasRole: (...roles: Role[]) => boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
  /** GET a core path with the bearer token. A 401 ends the session. */
  get: <T>(path: string) => Promise<T>;
  /** POST a JSON body to a core path with the bearer token. A 401 ends the session. */
  post: <T>(path: string, body?: unknown) => Promise<T>;
  /** PUT a JSON body to a core path with the bearer token. A 401 ends the session. */
  put: <T>(path: string, body: unknown) => Promise<T>;
  /** PATCH a JSON body to a core path with the bearer token. A 401 ends the session. */
  patch: <T>(path: string, body: unknown) => Promise<T>;
  /** DELETE a core path with the bearer token. A 401 ends the session. */
  del: (path: string) => Promise<void>;
  /** GET a file (a picture) from core with the bearer token. */
  getBlob: (path: string) => Promise<Blob>;
  /** Call the knowledge service with the bearer token. A 401 ends the session. */
  knowledge: <T>(path: string, init?: RequestInit) => Promise<T>;
  /** GET a file from the knowledge service (the original of a version) with the bearer token. */
  knowledgeBlob: (path: string) => Promise<Blob>;
}

const AuthContext = createContext<Auth | null>(null);

interface TokenResponse {
  access_token: string;
  expires_in: number;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>("loading");
  const [user, setUser] = useState<User | null>(null);
  const token = useRef<string | null>(readToken());
  const expiry = useRef<number | undefined>(undefined);

  const logout = useCallback(() => {
    window.clearTimeout(expiry.current);
    token.current = null;
    writeToken(null);
    setUser(null);
    setStatus("anonymous");
  }, []);

  const loadUser = useCallback(async () => {
    try {
      setUser(await request<User>("/v1/me", {}, token.current));
      setStatus("authenticated");
    } catch {
      logout();
    }
  }, [logout]);

  useEffect(() => {
    if (token.current) void loadUser();
    else setStatus("anonymous");
  }, [loadUser]);

  const login = useCallback(
    async (username: string, password: string) => {
      const issued = await request<TokenResponse>("/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
      token.current = issued.access_token;
      writeToken(issued.access_token);
      window.clearTimeout(expiry.current);
      expiry.current = window.setTimeout(logout, issued.expires_in * 1000);
      await loadUser();
    },
    [loadUser, logout],
  );

  const get = useCallback(
    async <T,>(path: string) => {
      try {
        return await request<T>(path, {}, token.current);
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) logout();
        throw error;
      }
    },
    [logout],
  );

  const post = useCallback(
    async <T,>(path: string, body: unknown = {}) => {
      try {
        return await request<T>(path, { method: "POST", body: JSON.stringify(body) }, token.current);
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) logout();
        throw error;
      }
    },
    [logout],
  );

  const put = useCallback(
    async <T,>(path: string, body: unknown) => {
      try {
        return await request<T>(path, { method: "PUT", body: JSON.stringify(body) }, token.current);
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) logout();
        throw error;
      }
    },
    [logout],
  );

  const patch = useCallback(
    async <T,>(path: string, body: unknown) => {
      try {
        return await request<T>(path, { method: "PATCH", body: JSON.stringify(body) }, token.current);
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) logout();
        throw error;
      }
    },
    [logout],
  );

  const del = useCallback(
    async (path: string) => {
      try {
        await request<void>(path, { method: "DELETE" }, token.current);
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) logout();
        throw error;
      }
    },
    [logout],
  );

  const getBlob = useCallback(
    async (path: string) => {
      try {
        return await requestBlob(path, token.current);
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) logout();
        throw error;
      }
    },
    [logout],
  );

  const knowledge = useCallback(
    async <T,>(path: string, init: RequestInit = {}) => {
      try {
        return await request<T>(path, init, token.current, KNOWLEDGE);
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) logout();
        throw error;
      }
    },
    [logout],
  );

  const knowledgeBlob = useCallback(
    async (path: string) => {
      try {
        return await requestBlob(path, token.current, KNOWLEDGE);
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) logout();
        throw error;
      }
    },
    [logout],
  );

  const value = useMemo<Auth>(
    () => ({
      status,
      user,
      hasRole: (...roles) => roles.some((role) => user?.roles.includes(role)),
      login,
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
    [status, user, login, logout, get, post, put, patch, del, getBlob, knowledge, knowledgeBlob],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): Auth {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("useAuth needs an AuthProvider");
  return auth;
}
