import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, tokenStore, type Me } from "./api";

interface AuthState {
  me: Me | null;
  loading: boolean;
  signIn: (token: string) => Promise<void>;
  signOut: () => void;
  can: (role: Me["role"]) => boolean;
}

const RANK = { viewer: 1, analyst: 2, admin: 3, owner: 4 } as const;
const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    if (!tokenStore.get()) {
      setMe(null);
      setLoading(false);
      return;
    }
    try {
      setMe(await api<Me>("/api/auth/me"));
    } catch {
      tokenStore.clear();
      setMe(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    const onLogout = () => setMe(null);
    window.addEventListener("terragrid:logout", onLogout);
    return () => window.removeEventListener("terragrid:logout", onLogout);
  }, [load]);

  const value: AuthState = {
    me,
    loading,
    signIn: async (token) => {
      tokenStore.set(token);
      await load();
    },
    signOut: () => {
      tokenStore.clear();
      setMe(null);
    },
    // UI hint only: the API enforces every permission server-side.
    can: (role) => !!me && RANK[me.role] >= RANK[role],
  };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
