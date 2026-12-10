import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  build: {
    chunkSizeWarningLimit: 1500, // antd is one cached vendor chunk (~430 kB gzip); pages and ECharts load on demand,
    rolldownOptions: { output: { codeSplitting: { groups: [
      { name: "echarts", test: /node_modules[\\/](echarts|zrender)/, priority: 30 },
      { name: "antd", test: /node_modules[\\/](antd|@ant-design|@rc-component|rc-[a-z-]+)[\\/]/, priority: 20 },
      { name: "vendor", test: /node_modules[\\/]/, priority: 10 },
    ] } } },
  },
  server: { port: 5173, proxy: { "/api": { target: process.env.VITE_API_PROXY ?? "http://localhost:8000", changeOrigin: true } } },
  test: { environment: "jsdom", globals: true, setupFiles: ["./src/test/setup.ts"], css: false },
});
