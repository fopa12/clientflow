import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 5174 et 8001 : StockMaster utilise 5173 et 8000, les deux peuvent tourner en même temps
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    strictPort: true,
    proxy: { "/api": "http://127.0.0.1:8001" },
  },
});
