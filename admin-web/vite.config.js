import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Khi dùng Backend của stack Docker local, đặt BACKEND_URL=http://127.0.0.1:18000.
const backendUrl = process.env.BACKEND_URL ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api/backend": { target: backendUrl, changeOrigin: true, rewrite: (path) => path.replace(/^\/api\/backend/, "") },
    },
  },
});
