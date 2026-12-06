import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// const backend = {
//   target: process.env.API_PROXY_TARGET || "http://127.0.0.1:8000",
//   changeOrigin: true,
// };

// export default defineConfig({
//   plugins: [react()],
//   server: {
//     port: 5173,
//     proxy: { "/api": backend, "/predict": backend },
//   },
// });

export default defineConfig({
  plugins: [react()],

  server: {
    host: "0.0.0.0",
    port: 5173,

    allowedHosts: ["revisit-confused-splotchy.ngrok-free.dev"],

    proxy: {
      "/api": {
        target: process.env.VITE_API_BASE_URL || "http://127.0.0.1:8000",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
