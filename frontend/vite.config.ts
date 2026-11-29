import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const api = process.env.VITE_PROXY_TARGET ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { port: 5173, proxy: { "/api": api } },
  build: {
    rollupOptions: {
      output: { manualChunks: { maps: ["leaflet", "react-leaflet"], charts: ["recharts"] } },
    },
  },
  preview: { port: 4173, proxy: { "/api": api } },
});
