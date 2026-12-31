import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig(({ mode }) => ({
  plugins: [react(), tailwindcss()],
  // Only serve the mock worker in development. Keep the production build clean.
  publicDir: mode === "mock" ? ".msw" : "public",
  server: {
    proxy: { "/api": "http://127.0.0.1:8080" },
  },
}));
