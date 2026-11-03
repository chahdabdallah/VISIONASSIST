import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    // Simulate browser features such as document and window.
    environment: "jsdom",

    // Run the shared setup before each test file.
    setupFiles: ["./src/tests/setup.ts"],

    // Clear mocked function history between tests.
    clearMocks: true,
  },
});
