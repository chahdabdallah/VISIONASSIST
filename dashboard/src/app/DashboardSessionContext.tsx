import { createContext, useContext, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";

interface DashboardSession {
  sessionId?: string;
  accessToken?: string;
  setSession: (sessionId: string, accessToken: string) => void;
  clearSession: () => void;
}

const SessionContext = createContext<DashboardSession | null>(null);

export function DashboardSessionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [sessionId, setSessionId] = useState<string>();
  const [accessToken, setAccessToken] = useState<string>();
  const value = useMemo<DashboardSession>(() => ({
    sessionId,
    accessToken,
    setSession: (nextSessionId, nextAccessToken) => {
      if (sessionId !== nextSessionId || accessToken !== nextAccessToken) {
        // API cache entries are session-scoped, but credentials are intentionally
        // never included in query keys. Clear protected results at identity changes.
        queryClient.clear();
      }
      setSessionId(nextSessionId);
      setAccessToken(nextAccessToken);
    },
    clearSession: () => {
      queryClient.clear();
      setSessionId(undefined);
      setAccessToken(undefined);
    },
  }), [sessionId, accessToken, queryClient]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

// This module intentionally exports a provider and its matching hook.
// eslint-disable-next-line react-refresh/only-export-components
export function useDashboardSession() {
  const value = useContext(SessionContext);
  if (!value) throw new Error("Dashboard session context is unavailable.");
  return value;
}
