import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// In development the API is the local docker-compose proxy (HTTP_PORT, 8080 by default).
const api = process.env.API_URL ?? "http://127.0.0.1:8080";
const toApi = { target: api, changeOrigin: true };

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": toApi,
      "/webhooks": toApi,
      "/seats": toApi,
      "/bookings": toApi,
      "/test": toApi,
    },
  },
  test: { environment: "jsdom" },
});
