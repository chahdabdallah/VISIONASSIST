import { createContext, useContext, useMemo, useState } from "react";
import type { ReactNode } from "react";

interface DashboardSession {
  sessionId?: string;
  accessToken?: string;
  setSession: (sessionId: string, accessToken: string) => void;
  clearSession: () => void;
}

const SessionContext = createContext<DashboardSession | null>(null);

export function DashboardSessionProvider({ children }: { children: ReactNode }) {
  const [sessionId, setSessionId] = useState<string>();
  const [accessToken, setAccessToken] = useState<string>();
  const value = useMemo<DashboardSession>(() => ({
    sessionId,
    accessToken,
    setSession: (nextSessionId, nextAccessToken) => {
      setSessionId(nextSessionId);
      setAccessToken(nextAccessToken);
    },
    clearSession: () => {
      setSessionId(undefined);
      setAccessToken(undefined);
    },
  }), [sessionId, accessToken]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useDashboardSession() {
  const value = useContext(SessionContext);
  if (!value) throw new Error("Dashboard session context is unavailable.");
  return value;
}
