import { defineConfig } from "vite";

export default defineConfig({
  build: {
    minify: false,
    lib: {
      entry: "./src/chartjs/entry/ChartJS.jsx",
      formats: ["es"],
      fileName: () => "ChartJS.jsx",
    },
    outDir: "../src/analytics_agent_ui/public/elements",
    emptyOutDir: false,
    rollupOptions: {
      external: ["react", "react/jsx-runtime"],
      output: {
        banner:
          "// Generated file. Do not edit directly.\n// Source: packages/ui/chart_template/src/chartjs/entry/ChartJS.jsx\n",
        minifyInternalExports: false,
      },
    },
  },
});
