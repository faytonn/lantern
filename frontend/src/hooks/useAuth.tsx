import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, type ReactNode } from "react";

import { api, setUnauthorizedHandler, tokenStore } from "@/services/api";
import type { TokenResponse, User } from "@/types/api";

interface AuthValue {
  user: User | null;
  loading: boolean;
  login: (login: string, password: string) => Promise<void>;
  register: (data: { email: string; username: string; password: string; display_name?: string }) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => api.get<User>("/auth/me"),
    enabled: !!tokenStore.get(),
    retry: false,
    staleTime: 5 * 60_000,
  });

  const logout = useCallback(() => {
    tokenStore.clear();
    qc.clear();
    qc.setQueryData(["me"], null);
  }, [qc]);

  useEffect(() => setUnauthorizedHandler(logout), [logout]);

  const accept = useCallback(
    (res: TokenResponse) => {
      tokenStore.set(res.access_token);
      qc.setQueryData(["me"], res.user);
    },
    [qc],
  );

  const value = useMemo<AuthValue>(
    () => ({
      user: tokenStore.get() ? (me.data ?? null) : null,
      loading: !!tokenStore.get() && me.isLoading,
      login: async (login, password) => accept(await api.post<TokenResponse>("/auth/login", { login, password })),
      register: async (data) => accept(await api.post<TokenResponse>("/auth/register", data)),
      logout,
    }),
    [me.data, me.isLoading, accept, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
