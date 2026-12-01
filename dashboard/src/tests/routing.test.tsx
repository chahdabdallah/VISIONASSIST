import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import App from "../app/App";
import { DashboardSessionProvider } from "../app/DashboardSessionContext";
import OverviewPage from "../features/overview/OverviewPage";
import LivePage from "../features/live/LivePage";
import FramesPage from "../features/frames/FramesPage";
import QuestionsPage from "../features/questions/QuestionsPage";
import SummaryPage from "../features/summary/SummaryPage";

// Render the real dashboard layout with an in-memory router.
function renderDashboard() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <DashboardSessionProvider>
        <MemoryRouter initialEntries={["/"]}>
          <Routes>
            <Route path="/" element={<App />}>
              <Route index element={<OverviewPage />} />
              <Route path="live" element={<LivePage />} />
              <Route path="frames" element={<FramesPage />} />
              <Route path="questions" element={<QuestionsPage />} />
              <Route path="summary" element={<SummaryPage />} />
            </Route>
          </Routes>
        </MemoryRouter>
      </DashboardSessionProvider>
    </QueryClientProvider>
  );
}

describe("Dashboard navigation", () => {
  it("displays Overview on startup", () => {
    renderDashboard();

    expect(
      screen.getByRole("heading", { name: "Overview" })
    ).toBeInTheDocument();

    expect(
      screen.getByRole("heading", { name: "No dashboard session selected" })
    ).toBeInTheDocument();
  });

  it("navigates to all dashboard pages", async () => {
    const user = userEvent.setup();

    renderDashboard();

    // Test the Live Stream navigation link.
    await user.click(screen.getByRole("link", { name: "Live Stream" }));
    expect(
      screen.getByRole("heading", { name: "Live Stream and Monitoring" })
    ).toBeInTheDocument();

    // Test the Frame Timeline navigation link.
    await user.click(screen.getByRole("link", { name: "Frame Timeline" }));
    expect(
      screen.getByRole("heading", { name: "Frame Timeline" })
    ).toBeInTheDocument();

    // Test the Q&A History navigation link.
    await user.click(screen.getByRole("link", { name: "Q&A History" }));
    expect(
      screen.getByRole("heading", { name: "Q&A History" })
    ).toBeInTheDocument();

    // Test the Trip Summary navigation link.
    await user.click(screen.getByRole("link", { name: "Trip Summary" }));
    expect(
      screen.getByRole("heading", { name: "Trip Summary" })
    ).toBeInTheDocument();

    // Return to the Overview page.
    await user.click(screen.getByRole("link", { name: "Overview" }));
    expect(
      screen.getByRole("heading", { name: "Overview" })
    ).toBeInTheDocument();
  });
});
