import { createBrowserRouter } from "react-router-dom"; // Create the browser router.
import App from "./App"; // Import the shared application layout.
import OverviewPage from "../features/overview/OverviewPage"; // Import Overview.
import LivePage from "../features/live/LivePage"; // Import Live Stream.
import FramesPage from "../features/frames/FramesPage"; // Import Frame Timeline.
import QuestionsPage from "../features/questions/QuestionsPage"; // Import Q&A History.
import SummaryPage from "../features/summary/SummaryPage"; // Import Trip Summary.

export const router = createBrowserRouter([ // Define the application routes.
  {
    path: "/", // Set the root URL.
    element: <App />, // Use the common dashboard layout.
    children: [ // Define pages displayed inside the layout.
      { index: true, element: <OverviewPage /> }, // URL: /
      { path: "live", element: <LivePage /> }, // URL: /live
      { path: "frames", element: <FramesPage /> }, // URL: /frames
      { path: "questions", element: <QuestionsPage /> }, // URL: /questions
      { path: "summary", element: <SummaryPage /> }, // URL: /summary
      { path: "*", element: <h1>Page not found</h1> }, // Handle invalid URLs.
    ],
  },
]);
