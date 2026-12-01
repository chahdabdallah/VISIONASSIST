import { QueryClient, QueryClientProvider } from "@tanstack/react-query"; // Import React Query.
import { RouterProvider } from "react-router-dom"; // Import the React Router provider.
import { router } from "./router"; // Import our route definitions.
import { DashboardSessionProvider } from "./DashboardSessionContext";

const queryClient = new QueryClient(); // Create one shared query client.

export default function Providers() { // Define the central application providers.
  return ( // Wrap the router with React Query.
    <QueryClientProvider client={queryClient}>
      <DashboardSessionProvider>
        <RouterProvider router={router} />
      </DashboardSessionProvider>
    </QueryClientProvider>
  );
}
