import { execFileSync } from "node:child_process";
import { defineConfig } from "vite";

/** Commit that this interface is built from, shown in the app. Null outside a Git checkout: nothing is guessed. */
function source() {
  try {
    const git = (...args: string[]) => execFileSync("git", args, { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }).trim();
    const app = [":/vitrifit2", ":/vitrifit_dma", ":/can_relax"];
    return { commit: git("rev-parse", "HEAD"), modified: git("status", "--porcelain", "--untracked-files=no", "--", ...app) !== "" };
  } catch { return null; }
}

export default defineConfig({
  define: { __VITRIFIT_SOURCE__: JSON.stringify(source()) },
  server: { host: "127.0.0.1", port: 5173, proxy: {"/api": "http://127.0.0.1:8000"} },
  build: { outDir: "dist" },
});
