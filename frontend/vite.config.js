// vite.config.js
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const target = process.env.VITE_PROXY_TARGET || "http://backend:8000"; // <<-- servicio docker

export default defineConfig({
  plugins: [react()],
  server: {
    host: true, // expone 0.0.0.0
    proxy: {
      "/api": {
        target,
        changeOrigin: true,
        secure: false,
      },
      // si sirves media:
      "/media": {
        target,
        changeOrigin: true,
        secure: false,
      },
    },
  },
});
