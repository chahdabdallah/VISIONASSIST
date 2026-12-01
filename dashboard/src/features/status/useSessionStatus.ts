import { useQuery } from "@tanstack/react-query";
import { apiRequest } from "../../api/client";
import type { ServiceStatus } from "../../types/api";

export function useSessionStatus(sessionId?: string, accessToken?: string) {
  return useQuery({
    queryKey: ["session-status", sessionId],
    enabled: Boolean(sessionId && accessToken),
    queryFn: () => apiRequest<ServiceStatus>(`/sessions/${sessionId}/status`, {
      headers: { Authorization: `Bearer ${accessToken}` },
    }),
    refetchInterval: () => document.visibilityState === "visible" ? 3_000 : false,
    refetchIntervalInBackground: false,
    retry: 1,
  });
}


