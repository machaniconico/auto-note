import { fileURLToPath, URL } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  server: { port: 1420, strictPort: true },
  test: {
    // 受け入れテスト(src/__acceptance__)は実装前は red なので、既存の単体テストとは別プロジェクトにする。
    projects: [
      {
        extends: true,
        test: {
          name: "unit",
          environment: "jsdom",
          include: ["src/**/*.test.{ts,tsx}"],
          exclude: ["node_modules/**", "dist/**", "src/__acceptance__/**"],
        },
      },
      {
        extends: true,
        test: {
          name: "acceptance",
          environment: "jsdom",
          include: ["src/__acceptance__/**/*.test.{ts,tsx}"],
        },
      },
    ],
  },
});
