import { createRequire } from "node:module";
import { mkdir, mkdtemp, realpath, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { createServer } from "vite";
import { projectFiles, startBridge } from "./bridge.mjs";

const webDir = fileURLToPath(new URL("../web/", import.meta.url));
const require = createRequire(new URL("../web/package.json", import.meta.url));
const { test: base, expect } = require("@playwright/test") as typeof import("@playwright/test");
type Bridge = Awaited<ReturnType<typeof startBridge>>;

interface Fixtures {
  project: ReturnType<typeof projectFiles>;
  sidecar: Pick<Bridge, "kill" | "restart" | "rpc">;
  relaunchApp: () => Promise<void>;
  bridge: Bridge;
}

export const test = base.extend<Fixtures>({
  project: async ({}, use) => {
    // Windows の TEMP は 8.3 短縮形(RUNNER~1)のことがあるので、サイドカーが返す絶対パスとそろえて長い形にする。
    const project = projectFiles(await realpath(await mkdtemp(join(tmpdir(), "auto-note-e2e-"))));
    try {
      await mkdir(project.articlesDir);
      await use(project);
    } finally {
      // Windows では止めた直後のサイドカーがファイルを掴んでいることがあるので再試行する。
      await rm(project.projectDir, { recursive: true, force: true, maxRetries: 5 });
    }
  },

  bridge: async ({ project }, use) => {
    const bridge = await startBridge(project.projectDir);
    try {
      await use(bridge);
    } finally {
      await bridge.close();
    }
  },

  sidecar: async ({ bridge }, use) => {
    const { kill, restart, rpc } = bridge;
    await use({ kill, restart, rpc });
  },

  baseURL: async ({ bridge, project }, use) => {
    const vite = await createServer({
      root: webDir,
      configFile: join(webDir, "vite.config.ts"),
      cacheDir: project.path(".vite"),
      // Give each server its own VITE_E2E_BRIDGE value without mutating process.env.
      define: { "import.meta.env.VITE_E2E_BRIDGE": JSON.stringify(bridge.url) },
      server: { host: "127.0.0.1", strictPort: false },
    });
    try {
      await vite.listen();
      const address = vite.httpServer?.address();
      if (!address || typeof address === "string") throw new Error("Vite did not bind a TCP port");
      await use(`http://127.0.0.1:${address.port}`);
    } finally {
      await vite.close();
    }
  },

  relaunchApp: async ({ page, sidecar }, use) => {
    await use(async () => {
      await sidecar.restart();
      await page.reload();
    });
  },
});

export { expect };
