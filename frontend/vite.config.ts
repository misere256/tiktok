import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const apiTarget = process.env.VITE_API_TARGET ?? "http://localhost:8765";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    watch: process.env.VITE_POLLING ? { usePolling: true, interval: 300 } : undefined,
    proxy: {
      "/api": apiTarget,
      "/media": apiTarget,
    },
  },
  build: {
    // Compatible avec des navigateurs un peu anciens (vieux Mac)
    target: ["es2020", "safari14", "chrome90", "firefox90"],
  },
});
