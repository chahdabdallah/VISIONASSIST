import { QueryClient, QueryClientProvider, useQueryClient } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { DashboardSessionProvider, useDashboardSession } from "../app/DashboardSessionContext";

function SessionControls() {
  const session = useDashboardSession();
  const client = useQueryClient();
  return <>
    <output>{session.sessionId ?? "signed out"}</output>
    <button onClick={() => session.setSession("session-a", "token-a")}>Sign in A</button>
    <button onClick={() => session.setSession("session-b", "token-b")}>Switch session</button>
    <button onClick={session.clearSession}>Forget session</button>
    <button onClick={() => client.setQueryData(["protected-frames", session.sessionId], ["private image metadata"])}>Cache protected data</button>
  </>;
}

describe("dashboard protected session cache", () => {
  it("clears protected query data when the session changes or is forgotten", async () => {
    const user = userEvent.setup();
    const client = new QueryClient();
    render(<QueryClientProvider client={client}><DashboardSessionProvider><SessionControls /></DashboardSessionProvider></QueryClientProvider>);

    await user.click(screen.getByRole("button", { name: "Sign in A" }));
    await user.click(screen.getByRole("button", { name: "Cache protected data" }));
    expect(client.getQueryCache().getAll()).toHaveLength(1);

    await user.click(screen.getByRole("button", { name: "Switch session" }));
    expect(client.getQueryCache().getAll()).toHaveLength(0);
    await user.click(screen.getByRole("button", { name: "Cache protected data" }));
    expect(client.getQueryCache().getAll()).toHaveLength(1);

    await user.click(screen.getByRole("button", { name: "Forget session" }));
    expect(screen.getByText("signed out")).toBeInTheDocument();
    expect(client.getQueryCache().getAll()).toHaveLength(0);
  });
});
