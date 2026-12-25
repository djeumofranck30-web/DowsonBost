import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ApiError, get, getToken, post, setToken } from "../api/client";
import type { User } from "../api/types";

interface AuthState {
  user: User | null;
  loading: boolean;
  /** The service could not be reached when the page opened: the person stays connected. */
  unreachable: string;
  /** Throws a 403 `ApiError` while a new account has not given the e-mailed `code`. */
  login: (email: string, password: string, code?: string) => Promise<void>;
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

  const logout = useCallback(() => {
    setToken(null);
    setUser(null);
    queryClient.clear();
  }, [queryClient]);

  useEffect(() => {
    if (!getToken()) return;
    get<User>("/users/me")
      .then(setUser)
      .catch((err) => {
        if (err instanceof ApiError && [401, 403, 404].includes(err.status)) logout();
        else setUnreachable(err instanceof Error ? err.message : String(err));
      })
      .finally(() => setLoading(false));
  }, [logout]);

  useEffect(() => {
    const onExpired = () => {
      setUser(null);
      queryClient.clear();
    };
    window.addEventListener("dowsonbost:logout", onExpired);
    return () => window.removeEventListener("dowsonbost:logout", onExpired);
  }, [queryClient]);

  const login = useCallback(async (email: string, password: string, code?: string) => {
    const response = await post<LoginResponse>("/auth/login", { email, password, code });
    setToken(response.access_token);
    setUser(response.user ?? (await get<User>("/users/me")));
  }, []);

  const value = useMemo(() => ({ user, loading, unreachable, login, logout, setUser }), [user, loading, unreachable, login, logout]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
