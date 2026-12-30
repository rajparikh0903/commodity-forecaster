import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// While developing, requests to /api go through this server, so the browser needs no permission from the API.
// Point it at a local API with:  API_TARGET=http://localhost:8000 npm run dev
const apiTarget = process.env.API_TARGET ?? "https://commodity-forecaster-api.onrender.com";

export default defineConfig({
  plugins: [react()],
  server: {
    fs: { allow: [".", "../evaluation/results.json", "../api/assistant/suggested.json"] },   // shared with the Python side
    proxy: { "/api": { target: apiTarget, changeOrigin: true, rewrite: path => path.replace(/^\/api/, "") } }
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    setupFiles: ["src/testSetup.ts"],
    restoreMocks: true
  }
});
