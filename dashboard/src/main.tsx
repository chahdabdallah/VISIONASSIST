import { StrictMode } from "react"; // Enable React's development checks.
import { createRoot } from "react-dom/client"; // Import React's browser renderer.
import Providers from "./app/providers"; // Load our application providers.
import "./index.css"; // Load global styling.

createRoot(document.getElementById("root")!).render( // Mount React in the root HTML element.
  <StrictMode>
    <Providers /> {/* Start the configured dashboard application. */}
  </StrictMode>
);
