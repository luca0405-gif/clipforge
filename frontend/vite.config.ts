import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const api = process.env.CLIPFORGE_API ?? "http://127.0.0.1:8765";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api/ws": { target: api.replace("http", "ws"), ws: true },
      "/api": { target: api, changeOrigin: true },
    },
  },
  build: { target: "es2022", sourcemap: true, chunkSizeWarningLimit: 900 },
  test: { environment: "jsdom", include: ["src/**/*.test.ts?(x)"] },
});
