"use client";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "./api";
import type { User } from "./types";

type Ctx = { user: User | null; loading: boolean; refresh: () => Promise<void>; setUser: (u: User | null) => void };
const SessionCtx = createContext<Ctx>({ user: null, loading: true, refresh: async () => {}, setUser: () => {} });

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const refresh = useCallback(async () => {
    try {
      const r = await api<{ user: User }>("/api/me");
      setUser(r.user);
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { refresh(); }, [refresh]);
  return <SessionCtx.Provider value={{ user, loading, refresh, setUser }}>{children}</SessionCtx.Provider>;
}

export const useSession = () => useContext(SessionCtx);
