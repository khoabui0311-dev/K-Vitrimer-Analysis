import { defineConfig } from "vite";

/** Interface of VitriFit 3. It shares the packages and the pure functions of 2.1 and has its own page and output. */
export default defineConfig({
  root: "v3",
  server: { host: "127.0.0.1", port: 5174, proxy: {"/api": "http://127.0.0.1:8030"} },
  build: { outDir: "../../../vitrifit3/dist", emptyOutDir: true, chunkSizeWarningLimit: 2000 },
});
