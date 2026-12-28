import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const appDir = fileURLToPath(new URL(".", import.meta.url));
const backendDir = fileURLToPath(new URL("../../backend", import.meta.url));
const sharedGeoConfig = fileURLToPath(
  new URL("../../backend/commons/geo_config.json", import.meta.url),
);

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@shared-geo": sharedGeoConfig,
    },
  },
  server: {
    port: 5174,
    fs: {
      allow: [appDir, backendDir],
    },
    proxy: {
      "/api": "http://localhost:8001",
    },
  },
});
