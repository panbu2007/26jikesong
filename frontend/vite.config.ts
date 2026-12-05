import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const proxy = {
  "/api": "http://127.0.0.1:8000",
  "/audio": "http://127.0.0.1:8000",
  "/ws": { target: "ws://127.0.0.1:8000", ws: true },
};

export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173, strictPort: true, proxy },
  preview: { proxy },
});
