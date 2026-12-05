/* 独立レビュー(P1 フロント)の 12 件の指摘の回帰テスト。テスト名の review-fN が指摘番号。 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, createRootRoute, createRoute, createRouter, Outlet, RouterProvider } from "@tanstack/react-router";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi, type Mock } from "vitest";
import { mockRpc } from "@/rpc/mock";
import { toRpcError } from "@/rpc/error";
import { ArticlesPage } from "./ArticlesPage";
import { createEditorStore } from "./editor-store";
import { Preview } from "./Preview";

const env = vi.hoisted(() => ({
  tauri: false,
  closeHandler: null as ((event: { preventDefault: () => void }) => Promise<void>) | null,
  destroy: null as unknown as Mock,
}));

vi.mock("@tauri-apps/api/core", async () => {
  const { mockRpc: fakeRpc } = await import("@/rpc/mock");
  return {
    isTauri: () => env.tauri,
    invoke: (_command: string, args: { method: string; params: Record<string, unknown> }) => fakeRpc(args.method, args.params),
  };
});
vi.mock("@tauri-apps/api/window", () => ({
  getCurrentWindow: () => ({
    onCloseRequested: (handler: (event: { preventDefault: () => void }) => Promise<void>) => {
      env.closeHandler = handler;
      return Promise.resolve(() => undefined);
    },
    destroy: env.destroy,
  }),
}));
vi.mock("@/rpc/mock", () => ({ mockRpc: vi.fn() }));
vi.mock("@/lib/opener", () => ({ openPath: vi.fn(), openExternal: vi.fn() }));

type Params = Record<string, unknown>;
type Handler = (params: Params) => unknown;
const fake = mockRpc as unknown as Mock<(method: string, params?: Params) => Promise<unknown>>;

const PATH_A = "articles/記事A.md";
const PATH_B = "articles/記事B.md";
const TEXT_A = "---\ntitle: 記事A\n---\n\n本文A\n";
const TEXT_B = "---\ntitle: 記事B\n---\n\n本文B\n";
const NO_AUTOSAVE = { exists: false, sizeBytes: 0, updatedAtMs: null, newerThanArticle: false, restorable: false };

let handlers: Record<string, Handler>;

function ref(path: string, hash: string) {
  return { path, name: path.split("/").pop(), absPath: `/proj/${path}`, hash, mtimeMs: 1000, sizeBytes: 10 };
}

function listItem(path: string, title: string, error: unknown = null) {
  return {
    path, name: path.split("/").pop(), mtimeMs: 1000, sizeBytes: 10, title, status: error ? null : "draft",
    scheduled: "", tags: [], summary: "", bodyChars: 10, issues: { errors: 0, warnings: 0 }, error,
  };
}

function articleGet(path: string, text?: string): unknown {
  const isA = path === PATH_A;
  return {
    ...ref(path, isA ? "hA" : "hB"),
    text: text ?? (isA ? TEXT_A : TEXT_B), newline: "lf", bom: false, parseError: null, autosave: NO_AUTOSAVE,
  };
}

function rpcError(kind: string, details: Params | null = null) {
  return toRpcError({ kind, message: `${kind} のエラー`, hint: null, retryable: false, traceId: "0".repeat(32), details });
}

/** 応答を手で返す RPC。 */
function deferred() {
  let resolve!: (value: unknown) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<unknown>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function calls(method: string): Params[] {
  return fake.mock.calls.filter(([name]) => name === method).map(([, params]) => params ?? {});
}

beforeEach(() => {
  env.tauri = false;
  env.closeHandler = null;
  env.destroy = vi.fn(() => Promise.resolve());
  handlers = {
    "articles.list": () => ({ items: [listItem(PATH_A, "記事A"), listItem(PATH_B, "記事B")], total: 2, totalAll: 2 }),
    "articles.get": (p) => articleGet(String(p.path)),
    "articles.save": (p) => ({ ...ref(String(p.path), "saved"), changed: true, parseError: null }),
    "autosave.write": () => ({ written: true, cleared: false, sizeBytes: 1, updatedAtMs: 1 }),
    "autosave.read": () => ({ ...NO_AUTOSAVE, text: null }),
    "preview.render": () => ({ title: "t", bodyMarkdown: "x", tags: [], issues: [], parseError: null }),
    "history.list": () => ({ revisions: [], dirAbsPath: "/proj/.auto-note/history/x" }),
  };
  fake.mockReset();
  fake.mockImplementation((method, params = {}) => {
    const handler = handlers[method];
    if (!handler) return Promise.reject(rpcError("not_found"));
    return Promise.resolve().then(() => handler(params));
  });
});

afterEach(() => {
  cleanup();
});

function wrap(children: React.ReactNode) {
  return (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{children}</QueryClientProvider>
  );
}

const editor = () => screen.getByRole<HTMLTextAreaElement>("textbox", { name: "エディタ" });
const row = (title: string) => screen.getByRole("button", { name: new RegExp(title) });

async function openPage(title = "記事A", text = TEXT_A) {
  render(wrap(<ArticlesPage />));
  fireEvent.click(await screen.findByRole("button", { name: new RegExp(title) }));
  await vi.waitFor(() => { expect(editor().value).toBe(text); });
}

function typeInto(value: string) {
  fireEvent.change(editor(), { target: { value } });
}

const ctrlS = (init: Params = {}) => fireEvent.keyDown(editor(), { key: "s", ctrlKey: true, ...init });

async function settle() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

test("review-f1 a late save response does not retarget the next save to the previous article", async () => {
  const late = deferred();
  handlers["articles.save"] = () => late.promise;
  await openPage();
  ctrlS();
  await vi.waitFor(() => { expect(calls("articles.save")).toHaveLength(1); });

  fireEvent.click(row("記事B"));
  await vi.waitFor(() => { expect(editor().value).toBe(TEXT_B); });
  late.resolve({ ...ref(PATH_A, "hA2"), changed: false, parseError: null });
  await settle();

  handlers["articles.save"] = (p) => ({ ...ref(String(p.path), "hB2"), changed: true, parseError: null });
  typeInto(TEXT_B + "追記");
  ctrlS();
  await vi.waitFor(() => { expect(calls("articles.save")).toHaveLength(2); });
  expect(calls("articles.save")[1]).toEqual({ path: PATH_B, text: TEXT_B + "追記", baseHash: "hB" });
});

test("review-f2 preview tolerates a render result with null issues (empty body)", () => {
  const empty = {
    title: null, bodyMarkdown: null, tags: null, issues: null,
    parseError: { reason: "empty_body" as const, message: "本文が空です" },
  };
  render(<Preview preview={empty} />);
  expect(screen.getByRole("region", { name: "プレビュー" }).textContent).toContain("本文が空です");
});

test("review-f3 list items with empty_body / yaml / frontmatter errors open in the editor", async () => {
  for (const reason of ["empty_body", "yaml", "frontmatter"] as const) {
    fake.mockClear();
    const parseError = { reason, message: `${reason} の説明` };
    handlers["articles.list"] = () => ({ items: [listItem(PATH_A, "記事A", parseError)], total: 1, totalAll: 1 });
    handlers["articles.get"] = (p) => ({ ...(articleGet(String(p.path), "---\ntitle: 記事A\n---\n") as object), parseError });
    render(wrap(<ArticlesPage />));
    fireEvent.click(await screen.findByRole("button", { name: /記事A/ }));
    await vi.waitFor(() => { expect(editor().value).toBe("---\ntitle: 記事A\n---\n"); });
    expect(calls("articles.get")).toEqual([{ path: PATH_A }]);
    expect(screen.queryByText(/読み取れません/)).toBeNull();
    cleanup();
  }
});

test("review-f4 route changes ask save/discard/cancel after writing the autosave", async () => {
  const root = createRootRoute({ component: Outlet });
  const articles = createRoute({ getParentRoute: () => root, path: "/articles", component: ArticlesPage });
  const settings = createRoute({ getParentRoute: () => root, path: "/settings", component: () => <p>設定画面</p> });
  const router = createRouter({
    routeTree: root.addChildren([articles, settings]),
    history: createMemoryHistory({ initialEntries: ["/articles"] }),
  });
  render(wrap(<RouterProvider router={router} />));
  fireEvent.click(await screen.findByRole("button", { name: /記事A/ }));
  await vi.waitFor(() => { expect(editor().value).toBe(TEXT_A); });
  typeInto(TEXT_A + "編集");

  void router.navigate({ to: "/settings" });
  let dialog = await screen.findByRole("dialog");
  expect(calls("autosave.write")).toContainEqual({ path: PATH_A, text: TEXT_A + "編集" });
  fireEvent.click(within(dialog).getByRole("button", { name: "キャンセル" }));
  await vi.waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
  expect(editor().value).toBe(TEXT_A + "編集");
  expect(screen.queryByText("設定画面")).toBeNull();

  void router.navigate({ to: "/settings" });
  dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("button", { name: "保存" }));
  expect(await screen.findByText("設定画面")).toBeTruthy();
  expect(calls("articles.save")).toEqual([{ path: PATH_A, text: TEXT_A + "編集", baseHash: "hA" }]);
});

test("review-f4 closing the Tauri window autosaves, then asks before destroying it", async () => {
  env.tauri = true;
  await openPage();
  await vi.waitFor(() => { expect(env.closeHandler).not.toBeNull(); });

  const clean = { preventDefault: vi.fn() };
  await act(() => env.closeHandler?.(clean));
  expect(clean.preventDefault).not.toHaveBeenCalled();

  typeInto(TEXT_A + "編集");
  const dirty = { preventDefault: vi.fn() };
  let closing: Promise<void> | undefined;
  act(() => {
    closing = env.closeHandler?.(dirty);
  });
  const dialog = await screen.findByRole("dialog");
  expect(dirty.preventDefault).toHaveBeenCalled();
  expect(calls("autosave.write")).toContainEqual({ path: PATH_A, text: TEXT_A + "編集" });
  expect(within(dialog).getByRole("button", { name: "保存" })).toBeTruthy();
  expect(env.destroy).not.toHaveBeenCalled();
  fireEvent.click(within(dialog).getByRole("button", { name: "破棄" }));
  await act(() => closing);
  expect(env.destroy).toHaveBeenCalledTimes(1);
});

test("review-f5 the previous editor is read-only while the next article loads, and a failed load can be retried", async () => {
  const loadB = deferred();
  handlers["articles.get"] = (p) => (p.path === PATH_B ? loadB.promise : articleGet(String(p.path)));
  await openPage();
  fireEvent.click(row("記事B"));
  await vi.waitFor(() => { expect(editor().readOnly).toBe(true); });
  typeInto(TEXT_A + "読み込み中の入力");
  expect(editor().value).toBe(TEXT_A);

  loadB.reject(rpcError("io"));
  await vi.waitFor(() => { expect(screen.queryByRole("textbox", { name: "エディタ" })).toBeNull(); });
  expect(screen.getByRole("alert")).toBeTruthy();

  handlers["articles.get"] = (p) => articleGet(String(p.path));
  fireEvent.click(row("記事B"));
  await vi.waitFor(() => { expect(editor().value).toBe(TEXT_B); });
  expect(calls("articles.get").filter((p) => p.path === PATH_B)).toHaveLength(2);
});

test("review-f6 save-and-switch keeps the editor read-only until the switch completes", async () => {
  const save = deferred();
  handlers["articles.save"] = () => save.promise;
  await openPage();
  typeInto("v1");
  fireEvent.click(row("記事B"));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "保存" }));
  await vi.waitFor(() => { expect(calls("articles.save")).toHaveLength(1); });

  expect(editor().readOnly).toBe(true);
  typeInto("v2");
  expect(editor().value).toBe("v1");

  save.resolve({ ...ref(PATH_A, "hA2"), changed: true, parseError: null });
  await vi.waitFor(() => { expect(editor().value).toBe(TEXT_B); });
  expect(calls("articles.save")).toEqual([{ path: PATH_A, text: "v1", baseHash: "hA" }]);
});

test("review-f7 conflict reload backs up the current editor text, not the failed request's text", async () => {
  const save = deferred();
  handlers["articles.save"] = () => save.promise;
  await openPage();
  typeInto("v1");
  ctrlS();
  await vi.waitFor(() => { expect(calls("articles.save")).toHaveLength(1); });
  typeInto("v2");
  save.reject(rpcError("conflict", { baseHash: "hA", currentHash: "h9" }));

  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "読み込む" }));
  await vi.waitFor(() => { expect(calls("articles.get")).toHaveLength(2); });
  expect(calls("autosave.write")).toEqual([{ path: PATH_A, text: "v2" }]);
});

test("review-f8 accepting autosave recovery blocks input until the draft is read", async () => {
  const read = deferred();
  const restorable = { exists: true, sizeBytes: 3, updatedAtMs: 5000, newerThanArticle: true, restorable: true };
  handlers["articles.get"] = (p) => ({ ...(articleGet(String(p.path)) as object), autosave: restorable });
  handlers["autosave.read"] = () => read.promise;
  render(wrap(<ArticlesPage />));
  fireEvent.click(await screen.findByRole("button", { name: /記事A/ }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "はい" }));
  await vi.waitFor(() => { expect(calls("autosave.read")).toHaveLength(1); });

  expect(editor().readOnly).toBe(true);
  typeInto(TEXT_A + "新しい入力");
  expect(editor().value).toBe(TEXT_A);
  read.resolve({ ...restorable, text: "退避本文" });
  await vi.waitFor(() => { expect(editor().value).toBe("退避本文"); });
  expect(editor().readOnly).toBe(false);
});

test("review-f8 a pending history restore does not let another article open and then get overwritten", async () => {
  const restore = deferred();
  handlers["history.restore"] = () => restore.promise;
  const store = createEditorStore(new QueryClient());
  await store.getState().requestSelect(PATH_A);
  store.getState().requestHistoryRestore("rev-1", "保存");
  const restoring = store.getState().confirmHistoryRestore(false);
  await vi.waitFor(() => { expect(calls("history.restore")).toHaveLength(1); });

  await store.getState().requestSelect(PATH_B);
  store.getState().setText(TEXT_B + "B の編集");
  expect(store.getState().doc?.path).toBe(PATH_A);
  expect(store.getState().text).toBe(TEXT_A);

  restore.resolve({ ...ref(PATH_A, "hA3"), beforeRestoreId: "b" });
  await restoring;
  expect(calls("articles.get").map((p) => p.path)).toEqual([PATH_A, PATH_A]);
  expect(store.getState().busy).toBeNull();
});

test("review-f8 the editor stays read-only while a history restore runs", async () => {
  const restore = deferred();
  handlers["history.restore"] = () => restore.promise;
  const store = createEditorStore(new QueryClient());
  await store.getState().requestSelect(PATH_A);
  store.getState().requestHistoryRestore("rev-1", "保存");
  const restoring = store.getState().confirmHistoryRestore(false);
  await vi.waitFor(() => { expect(calls("history.restore")).toHaveLength(1); });
  // 復元中にエディタは読み取り専用
  store.getState().setText("入力");
  expect(store.getState().text).toBe(TEXT_A);
  restore.resolve({ ...ref(PATH_A, "hA3"), beforeRestoreId: "b" });
  await restoring;
  expect(store.getState().busy).toBeNull();
});

test("review-f9 discard warns that edits are lost when the autosave failed", async () => {
  for (const kind of ["validation", "io", "sidecar_restarted"]) {
    handlers["autosave.write"] = () => {
      throw rpcError(kind);
    };
    await openPage();
    typeInto("x".repeat(64));
    fireEvent.click(row("記事B"));
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toMatch(/復元できず/);
    expect(dialog.textContent).not.toMatch(/復元できます/);
    cleanup();
  }
});

test("review-f10 ctrl+s during a pending save queues a follow-up save with the committed IME text", async () => {
  const first = deferred();
  handlers["articles.save"] = () => first.promise;
  await openPage();
  typeInto(TEXT_A + "1");
  ctrlS();
  await vi.waitFor(() => { expect(calls("articles.save")).toHaveLength(1); });

  fireEvent.compositionStart(editor());
  typeInto(TEXT_A + "1へんかん");
  ctrlS({ isComposing: true });
  typeInto(TEXT_A + "1変換");
  fireEvent.compositionEnd(editor());

  handlers["articles.save"] = (p) => ({ ...ref(String(p.path), "hA3"), changed: true, parseError: null });
  first.resolve({ ...ref(PATH_A, "hA2"), changed: true, parseError: null });
  await vi.waitFor(() => { expect(calls("articles.save")).toHaveLength(2); });
  expect(calls("articles.save")[1]).toEqual({ path: PATH_A, text: TEXT_A + "1変換", baseHash: "hA2" });
  await vi.waitFor(() => { expect(screen.queryByText("未保存")).toBeNull(); });
});

// SPEC §9(S9 で追加した単体テスト)
test("io error row tries get and offers retry", async () => {
  let gets = 0;
  handlers["articles.list"] = () => ({
    items: [listItem(PATH_A, "記事A", { reason: "io", message: "読めませんでした" })], total: 1, totalAll: 1,
  });
  handlers["articles.get"] = (p) => {
    gets += 1;
    if (gets === 1) throw toRpcError({ kind: "io", message: "読めませんでした", retryable: true });
    return articleGet(String(p.path));
  };
  render(wrap(<ArticlesPage />));
  fireEvent.click(await screen.findByRole("button", { name: /記事A/ }));
  const retry = await screen.findByRole("button", { name: "再試行" });
  expect(calls("articles.get")).toEqual([{ path: PATH_A }]);
  expect(screen.getByText(/再試行/, { selector: "p" })).toBeTruthy();
  expect(screen.queryByRole("textbox", { name: "エディタ" })).toBeNull();

  fireEvent.click(retry);
  await vi.waitFor(() => { expect(editor().value).toBe(TEXT_A); });
  expect(calls("articles.get")).toEqual([{ path: PATH_A }, { path: PATH_A }]);
  expect(screen.queryByRole("button", { name: "再試行" })).toBeNull();
});

test("restore offer survives autosave.read failure", async () => {
  const restorable = { exists: true, sizeBytes: 6, updatedAtMs: 5000, newerThanArticle: true, restorable: true };
  handlers["articles.get"] = (p) => ({ ...(articleGet(String(p.path)) as object), autosave: restorable });
  handlers["autosave.read"] = () => {
    throw toRpcError({ kind: "io", message: "退避を読めませんでした", retryable: true });
  };
  handlers["autosave.clear"] = () => ({ cleared: true });
  // 同じファイルの履歴復元テストが記事A の再提案を止めているので、記事B で見る。
  render(wrap(<ArticlesPage />));
  fireEvent.click(await screen.findByRole("button", { name: /記事B/ }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "はい" }));

  expect((await screen.findByRole("alert")).textContent).toContain("退避を読めませんでした");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(editor().value).toBe(TEXT_B);
  expect(editor().readOnly).toBe(false);
  expect(screen.queryByText("未保存")).toBeNull();
  expect(calls("autosave.clear")).toHaveLength(0);
});
