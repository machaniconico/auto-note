import childProcess from "node:child_process";
import { EventEmitter } from "node:events";
import { syncBuiltinESMExports } from "node:module";
import { join, resolve } from "node:path";
import { PassThrough, Writable } from "node:stream";
import { mock } from "node:test";
import { expect, test } from "./fixtures";

test("Windows bridge uses SystemRoot taskkill and reports tree shutdown failures", async () => {
  const platform = Object.getOwnPropertyDescriptor(process, "platform")!;
  const previousRoot = process.env.SystemRoot;
  const systemRoot = resolve("fake-windows");
  const taskkillCalls: unknown[][] = [];
  const stdout = new PassThrough();
  const pid = 1234;
  let launcherKills = 0;
  const sidecar = Object.assign(new EventEmitter(), {
    pid,
    exitCode: null as number | null,
    signalCode: null,
    stdin: new Writable({
      write(chunk, _encoding, callback) {
        const { id } = JSON.parse(String(chunk));
        stdout.write(JSON.stringify({ id, result: { protocolVersion: 1, projectDir: systemRoot } }) + "\n");
        callback();
      },
    }),
    stdout,
    kill() {
      launcherKills += 1;
      sidecar.emit("close");
    },
  });
  let outcome: Error | { code: number; stderr: string; stdout?: string } = { code: 5, stderr: "Access is denied." };
  const spawn = mock.method(childProcess, "spawn", (file: string, args: string[]) => {
    if (args?.[0] === "-m") return sidecar;
    taskkillCalls.push([file, args]);
    const taskkill = Object.assign(new EventEmitter(), { stdout: new PassThrough(), stderr: new PassThrough() });
    const result = outcome;
    queueMicrotask(() => {
      if (result instanceof Error) {
        taskkill.emit("error", result);
      } else {
        taskkill.stdout.end(result.stdout);
        taskkill.stderr.end(result.stderr);
        taskkill.emit("close", result.code, null);
      }
    });
    return taskkill;
  });
  syncBuiltinESMExports();
  let bridge: Awaited<ReturnType<typeof import("./bridge.mjs").startBridge>> | undefined;

  try {
    process.env.SystemRoot = systemRoot;
    const url = new URL("./bridge.mjs?windows-test", import.meta.url);
    // Load a separate instance with the Windows branch enabled, even on Linux CI.
    Object.defineProperty(process, "platform", { ...platform, value: "win32" });
    let windowsBridge: typeof import("./bridge.mjs");
    try {
      windowsBridge = await import(url.href);
    } finally {
      Object.defineProperty(process, "platform", platform);
    }
    bridge = await windowsBridge.startBridge(systemRoot);

    await expect(bridge.kill()).rejects.toThrow(/taskkill.*5.*Access is denied/);
    expect(taskkillCalls).toEqual([[join(systemRoot, "System32", "taskkill.exe"), ["/pid", String(pid), "/T", "/F"]]]);
    expect(launcherKills).toBe(0);

    outcome = new Error("spawn taskkill.exe ENOENT");
    await expect(bridge.kill()).rejects.toThrow("spawn taskkill.exe ENOENT");
    expect(launcherKills).toBe(0);

    sidecar.exitCode = 0;
    outcome = {
      code: 128,
      stderr: 'ERROR: The process "1234" not found.\r\nERROR: Access is denied.',
    };
    await expect(bridge.kill()).rejects.toThrow(/taskkill.*128[\s\S]*Access is denied/);
    expect(launcherKills).toBe(0);

    outcome = { code: 128, stderr: 'エラー: プロセス "1234" が見つかりませんでした。' };
    const stopping = bridge.kill();
    await expect.poll(() => taskkillCalls.length).toBe(4);
    sidecar.emit("close");
    await expect(stopping).resolves.toBeUndefined();
    expect(launcherKills).toBe(0);
  } finally {
    // Allow shutdown even when an assertion fails.
    sidecar.emit("close");
    try {
      await bridge?.close();
    } finally {
      spawn.mock.restore();
      syncBuiltinESMExports();
      if (previousRoot === undefined) delete process.env.SystemRoot;
      else process.env.SystemRoot = previousRoot;
    }
  }
});
