import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { invoke } from "@tauri-apps/api/core";
import { openPath as pluginOpenPath, openUrl } from "@tauri-apps/plugin-opener";
import { beforeEach, expect, test, vi } from "vitest";
import { openExternal, openPath, toProjectRelative } from "./opener";

vi.mock("@tauri-apps/api/core", () => ({
  isTauri: () => true,
  invoke: vi.fn((command: string, args: { method?: string }) =>
    Promise.resolve(command === "rpc" && args.method === "system.status" ? { projectDir: "/proj" } : null),
  ),
}));
vi.mock("@tauri-apps/plugin-opener", () => ({ openPath: vi.fn(), openUrl: vi.fn() }));

beforeEach(() => {
  vi.mocked(invoke).mockClear();
  vi.mocked(pluginOpenPath).mockClear();
  vi.mocked(openUrl).mockClear();
});

test("review-f11 paths open through the project-scoped Rust command with a relative path", async () => {
  await openPath("/proj/articles/記事A.md");
  await openPath("/proj/.auto-note/history/x");
  expect(vi.mocked(invoke).mock.calls.filter(([command]) => command === "open_project_path")).toEqual([
    ["open_project_path", { rel: "articles/記事A.md" }],
    ["open_project_path", { rel: ".auto-note/history/x" }],
  ]);
  expect(pluginOpenPath).not.toHaveBeenCalled();

  await expect(openPath("/other/articles/a.md")).rejects.toMatchObject({ kind: "validation" });
  expect(toProjectRelative("C:\\proj\\", "C:\\proj\\articles\\a.md")).toBe("articles/a.md");
  expect(toProjectRelative("/proj", "/project2/articles/a.md")).toBeNull();
});

test("review-f11 the capability no longer grants opener path access and URLs stay http(s) only", async () => {
  const capability = readFileSync(resolve(process.cwd(), "../src-tauri/capabilities/main.json"), "utf8");
  expect(capability).not.toMatch(/open-path/);
  expect(capability).toMatch(/opener:allow-open-url/);

  await openExternal("file:///etc/passwd");
  await openExternal("javascript:alert(1)");
  expect(openUrl).not.toHaveBeenCalled();
  await openExternal("https://note.com/");
  expect(openUrl).toHaveBeenCalledWith("https://note.com/");
});

test("review2-f9 native open uses a relative path derived from the sidecar's resolved project", async () => {
  vi.mocked(invoke).mockResolvedValueOnce({ projectDir: "/projects/first" });
  await openPath("/projects/first/articles/a.md");
  expect(invoke).toHaveBeenLastCalledWith("open_project_path", { rel: "articles/a.md" });

  vi.mocked(invoke).mockResolvedValueOnce({ projectDir: "/projects/first" });
  await expect(openPath("/projects/second/articles/a.md")).rejects.toMatchObject({ kind: "validation" });
  expect(vi.mocked(invoke).mock.calls.filter(([command]) => command === "open_project_path")).toHaveLength(1);
});
