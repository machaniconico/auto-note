import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { once } from "node:events";
import { existsSync } from "node:fs";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { homedir } from "node:os";
import { dirname, isAbsolute, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { createInterface } from "node:readline";

const require = createRequire(new URL("../web/package.json", import.meta.url));
const { WebSocketServer } = require("ws");

const timeoutMs = 30_000;
const windows = process.platform === "win32";
const repoDir = fileURLToPath(new URL("../../", import.meta.url));

/**
 * サイドカーを起動する Python。AUTO_NOTE_PYTHON → リポジトリ直下の venv(.venv / venv)
 * → ~/.venvs/auto-note → PATH 上の python(Windows)/ python3 の順に使う。
 */
export function sidecarPython() {
  if (process.env.AUTO_NOTE_PYTHON) return process.env.AUTO_NOTE_PYTHON;
  const executable = windows ? join("Scripts", "python.exe") : join("bin", "python");
  const venvs = [join(repoDir, ".venv"), join(repoDir, "venv"), join(homedir(), ".venvs", "auto-note")];
  const found = venvs.map((venv) => join(venv, executable)).find((candidate) => existsSync(candidate));
  return found ?? (windows ? "python" : "python3");
}
const restartedError = {
  code: -32000,
  message: "Sidecar stopped",
  data: { kind: "sidecar_restarted", message: "Sidecar stopped", retryable: true },
};

/** @param {string} dir */
export function projectFiles(dir) {
  const projectDir = resolve(dir);

  /** @param {string} name */
  function path(name) {
    const absolute = resolve(projectDir, name);
    const local = relative(projectDir, absolute);
    if (local === ".." || local.startsWith(".." + sep) || isAbsolute(local)) {
      throw new Error(`Path is outside the test project: ${name}`);
    }
    return absolute;
  }

  return {
    projectDir,
    articlesDir: path("articles"),
    path,
    /** @param {string} name */
    readFile: (name) => readFile(path(name)),
    /** @param {string} name @param {string | Uint8Array} contents */
    async writeFile(name, contents) {
      const file = path(name);
      await mkdir(dirname(file), { recursive: true });
      await writeFile(file, contents);
    },
  };
}

/** @param {string} projectDir */
export async function startBridge(projectDir) {
  const project = projectFiles(projectDir);
  const path = `/${randomUUID()}`;
  const server = new WebSocketServer({ host: "127.0.0.1", port: 0, path });
  let current;
  let nextId = 0;
  let lifecycle = Promise.resolve();
  const pending = new Map();

  function request(child, method, params) {
    if (!child || child.process.killed) return Promise.reject(restartedError);
    // Each page can reuse its own IDs. The Python process sees a single ID sequence.
    const id = ++nextId;
    const line = JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n";
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        finish(id, "reject", {
          code: -32603,
          message: `Sidecar RPC timed out: ${method}`,
        });
      }, timeoutMs);
      pending.set(id, { child, resolve, reject, timer });
      child.process.stdin.write(line, (error) => {
        if (error) finish(id, "reject", restartedError);
      });
    });
  }

  function finish(id, action, value) {
    const request = pending.get(id);
    if (!request) return;
    clearTimeout(request.timer);
    pending.delete(id);
    request[action](value);
  }

  function send(socket, message) {
    if (socket.readyState === 1) socket.send(JSON.stringify(message));
  }

  function startChild() {
    const processHandle = spawn(
      sidecarPython(),
      ["-m", "auto_note.api.server", "--project-dir", project.projectDir, "--enable-test-methods"],
      { env: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" }, stdio: ["pipe", "pipe", "inherit"] },
    );
    const child = { process: processHandle, ready: false, closed: undefined };
    let spawnError;
    processHandle.on("error", (error) => { spawnError = error; });
    // A kill can interrupt a queued write. The write callback settles its request.
    processHandle.stdin.on("error", () => {});
    const lines = createInterface({ input: processHandle.stdout });
    lines.on("line", (line) => {
      const message = JSON.parse(line);
      if ("id" in message) {
        if (message.error) finish(message.id, "reject", message.error);
        else finish(message.id, "resolve", message.result);
      } else {
        for (const socket of server.clients) send(socket, message);
      }
    });
    child.closed = new Promise((resolve) => {
      processHandle.once("close", () => {
        if (current === child) current = undefined;
        for (const [id, request] of pending) {
          if (request.child === child) finish(id, "reject", spawnError ?? restartedError);
        }
        resolve();
      });
    });
    current = child;
    return child;
  }

  async function stopChild() {
    const child = current;
    if (!child) return;
    // Windows の venv の python.exe は本体を子プロセスで起動するランチャーなので、プロセスツリーごと止める。
    if (windows) {
      const { pid } = child.process;
      if (pid !== undefined) {
        const systemRoot = process.env.SystemRoot;
        if (!systemRoot || !isAbsolute(systemRoot)) {
          throw new Error("SystemRoot must be an absolute path to run taskkill.exe");
        }
        const executable = join(systemRoot, "System32", "taskkill.exe");
        const taskkill = spawn(executable, ["/pid", String(pid), "/T", "/F"], { stdio: ["ignore", "pipe", "pipe"] });
        let reportedTermination = false;
        taskkill.stdout.on("data", () => { reportedTermination = true; });
        let stderr = "";
        taskkill.stderr.setEncoding("utf8").on("data", (chunk) => { stderr += chunk; });
        const [code, signal] = await once(taskkill, "close");
        // An absent PID produces a single diagnostic quoting that PID. Reject
        // partial tree failures, which can also return 128.
        const exited = child.process.exitCode !== null || child.process.signalCode !== null;
        const diagnostic = stderr.trim();
        const missing = code === 128 && exited && !reportedTermination
          && diagnostic.includes(`"${pid}"`) && !/[\r\n]/.test(diagnostic);
        if (code !== 0 && !missing) {
          const status = signal ?? `exit code ${code}`;
          throw new Error(`taskkill.exe failed for PID ${pid} (${status})${diagnostic ? `: ${diagnostic}` : ""}`);
        }
      }
    } else {
      child.process.kill("SIGKILL");
    }
    await child.closed;
  }

  function queue(operation) {
    const result = lifecycle.then(operation);
    lifecycle = result.catch(() => {});
    return result;
  }

  function restart() {
    return queue(async () => {
      await stopChild();
      const child = startChild();
      try {
        const hello = await request(child, "system.hello", {
          clientProtocol: 1,
          clientVersion: "e2e",
        });
        if (hello.protocolVersion !== 1 || !hello.projectDir) throw new Error("Invalid sidecar hello");
        child.ready = true;
      } catch (error) {
        await stopChild();
        throw new Error(`Could not start the Python sidecar: ${error.message}`, { cause: error });
      }
    });
  }

  /** @param {string} method @param {Record<string, unknown>} [params] @returns {Promise<unknown>} */
  function rpc(method, params = {}) {
    return request(current?.ready ? current : undefined, method, params);
  }

  server.on("connection", (socket) => {
    socket.on("error", () => socket.terminate());
    socket.on("message", async (data) => {
      let message;
      try {
        message = JSON.parse(data.toString());
      } catch {
        socket.close(1007, "Expected JSON-RPC");
        return;
      }
      if (message?.jsonrpc !== "2.0" || !Number.isSafeInteger(message.id) || typeof message.method !== "string") {
        socket.close(1007, "Expected a JSON-RPC request");
        return;
      }
      const response = { jsonrpc: "2.0", id: message.id };
      try {
        const result = await rpc(message.method, message.params);
        send(socket, { ...response, result });
      } catch (error) {
        send(socket, { ...response, error });
      }
    });
  });

  async function close() {
    try {
      await queue(stopChild);
    } finally {
      for (const socket of server.clients) socket.terminate();
      await new Promise((resolve) => server.close(resolve));
    }
  }

  try {
    await once(server, "listening");
    await restart();
    return {
      ...project,
      url: `ws://127.0.0.1:${server.address().port}${path}`,
      rpc,
      kill: () => queue(stopChild),
      restart,
      close,
    };
  } catch (error) {
    await close();
    throw error;
  }
}
