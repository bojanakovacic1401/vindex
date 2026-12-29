import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const target = process.env.VINDEX_API_TARGET ?? "http://127.0.0.1:8000";
const proxy = {
  "/api": { target, changeOrigin: true },
  "/health": { target, changeOrigin: true },
  "/ready": { target, changeOrigin: true },
  "/docs": { target, changeOrigin: true },
  "/openapi.json": { target, changeOrigin: true },
  "/redoc": { target, changeOrigin: true },
};
export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173, strictPort: true, proxy },
  preview: { host: "127.0.0.1", port: 4173, strictPort: true, proxy },
});
