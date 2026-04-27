import { defineConfig } from "vite";

export default defineConfig({
  build: {
    lib: {
      entry: "./src/index.js",
      formats: ["iife"],
      name: "ChartJSInit",
      fileName: () => "chartjs.bundle.js",
    },
    // Output directly into the Chainlit public directory
    outDir: "../src/analytics_agent_ui/public",
    emptyOutDir: false,
  },
});
