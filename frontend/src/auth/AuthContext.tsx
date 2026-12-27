import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ApiError, get, getToken, post, setToken } from "../api/client";
import type { User } from "../api/types";
import { checkPush, silencePush } from "../lib/push";

interface AuthState {
  user: User | null;
  loading: boolean;
  /** The service could not be reached when the page opened: the person stays connected. */
  unreachable: string;
  /**
   * Throws an `ApiError`: 403 while a new account has not given the e-mailed `code`,
   * 428 while an account with two-factor authentication has not given `otp`.
   */
  login: (email: string, password: string, code?: string, otp?: string) => Promise<void>;
  openSession: (response: LoginResponse) => Promise<void>;
  logout: () => void;
  setUser: (user: User) => void;
}

const AuthContext = createContext<AuthState | null>(null);

interface LoginResponse {
  access_token: string;
  user: User | null;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState<boolean>(() => Boolean(getToken()));
  const [unreachable, setUnreachable] = useState("");

  const close = useCallback(() => {
    setToken(null);
    setUser(null);
    queryClient.clear();
  }, [queryClient]);

  // A session that ends by itself keeps its notifications: that is when they are useful.
  const logout = useCallback(() => {
    void silencePush().catch(() => undefined);
    close();
  }, [close]);

  useEffect(() => {
    if (!getToken()) return;
    get<User>("/users/me")
      .then(setUser)
      .catch((err) => {
        if (err instanceof ApiError && [401, 403, 404].includes(err.status)) close();
        else setUnreachable(err instanceof Error ? err.message : String(err));
      })
      .finally(() => setLoading(false));
  }, [close]);

  // On a shared browser, the next person must not get the notifications of the previous one.
  const userId = user?.id;
  useEffect(() => {
    if (userId) void checkPush().catch(() => undefined);
  }, [userId]);

  useEffect(() => {
    const onExpired = () => {
      setUser(null);
      queryClient.clear();
    };
    window.addEventListener("dowsonbost:logout", onExpired);
    return () => window.removeEventListener("dowsonbost:logout", onExpired);
  }, [queryClient]);

  const openSession = useCallback(async (response: LoginResponse) => {
    setToken(response.access_token);
    setUser(response.user ?? (await get<User>("/users/me")));
  }, []);

  const login = useCallback(async (email: string, password: string, code?: string, otp?: string) => {
    await openSession(await post<LoginResponse>("/auth/login", { email, password, code, otp }));
  }, [openSession]);

  const value = useMemo(
    () => ({ user, loading, unreachable, login, openSession, logout, setUser }),
    [user, loading, unreachable, login, openSession, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
