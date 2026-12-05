/* 独立レビュー(P1 フロント)の 12 件の指摘の回帰テスト。テスト名の review-fN が指摘番号。 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, createRootRoute, createRoute, createRouter, Outlet, RouterProvider } from "@tanstack/react-router";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi, type Mock } from "vitest";
import { mockRpc } from "@/rpc/mock";
import { toRpcError } from "@/rpc/error";
import { ArticlesPage } from "./ArticlesPage";
import { createEditorStore, isDirty } from "./editor-store";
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

test("dirty-1 dirty mark stays until save succeeds", async () => {
  const pending = deferred();
  handlers["articles.save"] = () => pending.promise;
  await openPage();
  typeInto(TEXT_A + "追記");
  expect(screen.getByText("未保存")).toBeTruthy();

  ctrlS();
  await vi.waitFor(() => { expect(calls("articles.save")).toHaveLength(1); });
  expect(screen.getByText("未保存")).toBeTruthy();

  pending.resolve({ ...ref(PATH_A, "saved"), changed: true, parseError: null });
  await vi.waitFor(() => { expect(screen.queryByText("未保存")).toBeNull(); });
});

test.each(["conflict", "io", "sidecar_restarted"])("dirty-2 failed save keeps dirty mark (%s)", async (kind) => {
  const pending = deferred();
  handlers["articles.save"] = () => pending.promise;
  await openPage();
  typeInto(TEXT_A + "追記");

  ctrlS();
  await vi.waitFor(() => { expect(calls("articles.save")).toHaveLength(1); });
  expect(screen.getByText("未保存")).toBeTruthy();

  pending.reject(rpcError(kind));
  expect(await screen.findByRole(kind === "conflict" ? "dialog" : "alert")).toBeTruthy();
  expect(screen.getByText("未保存")).toBeTruthy();
});

test("ctrl-s-global ctrl+s on body saves", async () => {
  const restored = TEXT_A + "退避した編集";
  const autosave = { ...NO_AUTOSAVE, exists: true, sizeBytes: 20, restorable: true };
  handlers["articles.get"] = () => ({ ...(articleGet(PATH_A) as object), autosave });
  handlers["autosave.read"] = () => ({ ...autosave, text: restored });
  await openPage();

  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "はい" }));
  await vi.waitFor(() => { expect(editor().value).toBe(restored); });
  expect(document.activeElement).toBe(document.body);

  expect(fireEvent.keyDown(document.body, { key: "s", ctrlKey: true })).toBe(false);
  await vi.waitFor(() => { expect(screen.queryByText("未保存")).toBeNull(); });
  expect(calls("articles.save")).toEqual([{ path: PATH_A, text: restored, baseHash: "hA" }]);
});

test("review-f1 a late save response does not retarget the next save to the previous article", async () => {
  const late = deferred();
  handlers["articles.save"] = () => late.promise;
  await openPage();
  ctrlS();
  await vi.waitFor(() => { expect(calls("articles.save")).toHaveLength(1); });

  fireEvent.click(row("記事B"));
  await settle();
  expect(editor().value).toBe(TEXT_A);
  expect(calls("articles.get")).toEqual([{ path: PATH_A }]);
  late.resolve({ ...ref(PATH_A, "hA2"), changed: false, parseError: null });
  await vi.waitFor(() => { expect(editor().value).toBe(TEXT_B); });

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

test("review2-f1 Ctrl+S during a pending load cannot save the old editor", async () => {
  const loadB = deferred();
  handlers["articles.get"] = (p) => p.path === PATH_B ? loadB.promise : articleGet(PATH_A);
  await openPage();
  fireEvent.click(row("記事B"));
  await vi.waitFor(() => { expect(editor().readOnly).toBe(true); });
  ctrlS();
  await settle();
  expect(calls("articles.save")).toEqual([]);

  loadB.resolve(articleGet(PATH_B));
  await vi.waitFor(() => { expect(editor().value).toBe(TEXT_B); });
  fireEvent.click(screen.getByRole("button", { name: "ファイルを開く" }));
  const { openPath } = await import("@/lib/opener");
  expect(openPath).toHaveBeenLastCalledWith(`/proj/${PATH_B}`);
  expect(calls("articles.save")).toEqual([]);
});

test.each(["route", "switch", "window"] as const)("review2-f2 %s Discard backs up the latest revision before allowing departure", async (kind) => {
  const first = deferred();
  const latest = deferred();
  handlers["autosave.write"] = (p) => p.text === "v1" ? first.promise : latest.promise;
  const store = createEditorStore(new QueryClient());
  const actions = store.getState();
  await actions.requestSelect(PATH_A);
  actions.setText("v1");

  // Route and window deliberately share this exact entry point.
  const departure = kind === "switch" ? actions.requestSelect(PATH_B) : actions.requestLeave();
  await vi.waitFor(() => { expect(calls("autosave.write")).toEqual([{ path: PATH_A, text: "v1" }]); });
  actions.setText("v2");
  first.resolve({ written: true, sizeBytes: 2 });
  await vi.waitFor(() => { expect(store.getState().dialog?.kind).toBe("leave"); });

  let departed = false;
  void departure.then(() => { departed = true; });
  actions.leaveDiscard();
  await vi.waitFor(() => { expect(calls("autosave.write")).toEqual([
    { path: PATH_A, text: "v1" }, { path: PATH_A, text: "v2" },
  ]); });
  expect(departed).toBe(false);
  expect(store.getState().busy).toBe("switching");

  latest.resolve({ written: true, sizeBytes: 2 });
  await departure;
  expect(departed).toBe(true);
  if (kind === "switch") expect(store.getState().doc?.path).toBe(PATH_B);
});

test.each([false, true])("review2-f3 overlapping route, switch and close requests share the decision %s", async (allowed) => {
  const draft = deferred();
  handlers["autosave.write"] = () => draft.promise;
  const store = createEditorStore(new QueryClient());
  const actions = store.getState();
  await actions.requestSelect(PATH_A);
  actions.setText("編集");

  const route = actions.requestLeave();
  await vi.waitFor(() => { expect(calls("autosave.write")).toHaveLength(1); });
  const selection = actions.requestSelect(PATH_B);
  const close = actions.requestLeave();
  draft.resolve({ written: true, sizeBytes: 6 });
  await vi.waitFor(() => { expect(store.getState().dialog?.kind).toBe("leave"); });

  if (allowed) actions.leaveDiscard();
  else actions.dismiss();
  expect(await Promise.all([route, close])).toEqual([allowed, allowed]);
  await selection;
  expect(calls("autosave.write")).toHaveLength(1);
  expect(store.getState().doc?.path).toBe(allowed ? PATH_B : PATH_A);
});

test("review2-f4 undo stays dirty across an in-flight save and must be saved before leaving", async () => {
  const first = deferred();
  handlers["articles.save"] = () => first.promise;
  const store = createEditorStore(new QueryClient());
  const actions = store.getState();
  await actions.requestSelect(PATH_A);
  actions.setText("v1");
  actions.setText(TEXT_A);
  expect(isDirty(store.getState())).toBe(false);

  actions.setText("v1");
  const saving = actions.save();
  await vi.waitFor(() => { expect(calls("articles.save")).toHaveLength(1); });
  // SPEC §9: 未保存の表示は保存の成功まで消えない(dirty-1 と同じ契約)
  expect(isDirty(store.getState())).toBe(true);
  actions.setText(TEXT_A);
  const switchToB = actions.requestSelect(PATH_B);
  expect(isDirty(store.getState())).toBe(true);
  first.resolve({ ...ref(PATH_A, "v1-hash"), changed: true, parseError: null });
  await saving;
  await vi.waitFor(() => { expect(store.getState().dialog?.kind).toBe("leave"); });
  expect(isDirty(store.getState())).toBe(true);

  handlers["articles.save"] = () => ({ ...ref(PATH_A, "v0-hash"), changed: true, parseError: null });
  await actions.leaveSave();
  await switchToB;
  expect(calls("articles.save")[1]).toEqual({ path: PATH_A, text: TEXT_A, baseHash: "v1-hash" });
  expect(store.getState().doc?.path).toBe(PATH_B);
});

test("review2-f5 an old queued save cannot write B or break B's save ordering", async () => {
  const a = deferred();
  const b = deferred();
  handlers["articles.save"] = () => a.promise;
  const store = createEditorStore(new QueryClient());
  const actions = store.getState();
  await actions.requestSelect(PATH_A);
  const firstA = actions.save();
  await vi.waitFor(() => { expect(calls("articles.save")).toHaveLength(1); });
  const selecting = actions.requestSelect(PATH_B);
  const queuedA = actions.save();
  a.resolve({ ...ref(PATH_A, "hA2"), changed: false, parseError: null });
  await Promise.all([firstA, queuedA, selecting]);
  expect(calls("articles.save").map((call) => call.path)).toEqual([PATH_A]);

  handlers["articles.save"] = () => b.promise;
  actions.setText("b1");
  const firstB = actions.save();
  await vi.waitFor(() => { expect(calls("articles.save")).toHaveLength(2); });
  actions.setText("b2");
  const secondB = actions.save();
  await settle();
  expect(calls("articles.save")).toHaveLength(2);
  handlers["articles.save"] = () => ({ ...ref(PATH_B, "hB3"), changed: true, parseError: null });
  b.resolve({ ...ref(PATH_B, "hB2"), changed: true, parseError: null });
  await Promise.all([firstB, secondB]);
  expect(calls("articles.save").slice(1)).toEqual([
    { path: PATH_B, text: "b1", baseHash: "hB" },
    { path: PATH_B, text: "b2", baseHash: "hB2" },
  ]);
});

test("review2-f6 a successful zero-byte draft does not promise recovery", async () => {
  handlers["autosave.write"] = () => ({ written: true, cleared: false, sizeBytes: 0, updatedAtMs: 1 });
  await openPage();
  typeInto("");
  fireEvent.click(row("記事B"));
  const dialog = await screen.findByRole("dialog");
  expect(dialog.textContent).toContain("復元できず");
  expect(dialog.textContent).not.toContain("復元できます");
  fireEvent.click(within(dialog).getByRole("button", { name: "破棄" }));
  await vi.waitFor(() => { expect(editor().value).toBe(TEXT_B); });
});

test("review2-f7 a failed history restore allows a later draft recovery", async () => {
  const path = "articles/復元テスト.md";
  let draft = "";
  handlers["history.restore"] = () => { throw rpcError("io"); };
  handlers["autosave.write"] = (p) => {
    draft = String(p.text);
    return { written: true, cleared: false, sizeBytes: draft.length, updatedAtMs: 5000 };
  };
  handlers["articles.get"] = (p) => ({
    ...(articleGet(String(p.path)) as object),
    autosave: { ...NO_AUTOSAVE, restorable: p.path === path && draft.length > 0 },
  });

  const store = createEditorStore(new QueryClient());
  const actions = store.getState();
  await actions.requestSelect(path);
  actions.requestHistoryRestore("rev-1", "保存");
  await actions.confirmHistoryRestore(false);
  expect(store.getState().error?.kind).toBe("io");

  actions.setText("later draft");
  const selectB = actions.requestSelect(PATH_B);
  await vi.waitFor(() => { expect(store.getState().dialog?.kind).toBe("leave"); });
  actions.leaveDiscard();
  await selectB;
  await actions.requestSelect(path);
  expect(store.getState().dialog?.kind).toBe("restore");
});

test.each([
  ["review3-f1 a successful history restore keeps later drafts recoverable", "history"],
  ["review3-f1b declining an offer does not hide a newer draft", "decline"],
] as const)("%s", async (_name, source) => {
  const path = `articles/${source}-restore.md`;
  let draft = "earlier draft";
  let savedText = TEXT_A;
  handlers["history.restore"] = () => {
    savedText = "restored history";
    return { ...ref(path, "restored"), beforeRestoreId: "rev-2" };
  };
  handlers["autosave.write"] = (p) => {
    expect(p.path).toBe(path);
    draft = String(p.text);
    return { written: true, cleared: false, sizeBytes: draft.length, updatedAtMs: 5000 };
  };
  handlers["articles.get"] = (p) => p.path === path ? {
    ...(articleGet(path, savedText) as object),
    autosave: { ...NO_AUTOSAVE, restorable: source === "decline" || draft === "later draft" },
  } : articleGet(String(p.path));

  const store = createEditorStore(new QueryClient());
  const actions = store.getState();
  await actions.requestSelect(path);
  if (source === "history") {
    actions.requestHistoryRestore("rev-1", "保存");
    await actions.confirmHistoryRestore(false);
    expect(store.getState().text).toBe("restored history");
  } else {
    expect(store.getState().dialog?.kind).toBe("restore");
    actions.restoreDecline();
    await actions.requestSelect(PATH_B);
    await actions.requestSelect(path);
    expect(store.getState().dialog).toBeNull();
  }

  actions.setText("later draft");
  const selectB = actions.requestSelect(PATH_B);
  await vi.waitFor(() => {
    expect(store.getState().dialog).toMatchObject({ kind: "leave", backup: "recoverable" });
  });
  actions.leaveDiscard();
  await selectB;
  expect(store.getState().current).toBe(PATH_B);
  expect(draft).toBe("later draft");
  await actions.requestSelect(path);
  expect(store.getState().dialog?.kind).toBe("restore");
});

test.each(["failed", "zero-byte"] as const)("review4-m3 a %s backup keeps a declined restore offer hidden", async (outcome) => {
  const path = `articles/declined-${outcome}.md`;
  handlers["articles.list"] = () => ({ items: [listItem(path, "記事A"), listItem(PATH_B, "記事B")], total: 2, totalAll: 2 });
  // Keep reporting the original draft as restorable so this exercises the decline state.
  handlers["articles.get"] = (p) => p.path === path ? {
    ...(articleGet(path, TEXT_A) as object),
    autosave: { exists: true, sizeBytes: 5, updatedAtMs: 5000, newerThanArticle: true, restorable: true },
  } : articleGet(String(p.path));
  handlers["autosave.write"] = () => {
    if (outcome === "failed") throw rpcError("io");
    return { written: true, cleared: false, sizeBytes: 0, updatedAtMs: 5000 };
  };

  await openPage();
  const offer = await screen.findByRole("dialog", { name: "退避した内容があります" });
  fireEvent.click(within(offer).getByRole("button", { name: "いいえ" }));
  const text = outcome === "failed" ? "later draft" : "";
  typeInto(text);
  fireEvent.click(row("記事B"));
  const leave = await screen.findByRole("dialog", { name: "未保存の変更があります" });
  expect(leave.textContent).toContain("復元できず");
  expect(calls("autosave.write")).toEqual([{ path, text }]);
  fireEvent.click(within(leave).getByRole("button", { name: "破棄" }));
  await vi.waitFor(() => { expect(editor().value).toBe(TEXT_B); });

  fireEvent.click(row("記事A"));
  await vi.waitFor(() => { expect(editor().value).toBe(TEXT_A); });
  expect(screen.queryByRole("dialog", { name: "退避した内容があります" })).toBeNull();
});

test("review2-fminor a nonretryable load error does not tell users to click Retry", async () => {
  handlers["articles.get"] = () => { throw rpcError("not_found"); };
  render(wrap(<ArticlesPage />));
  fireEvent.click(await screen.findByRole("button", { name: /記事A/ }));
  await screen.findByRole("alert");
  expect(screen.queryByText(/再試行/)).toBeNull();
  expect(screen.queryByRole("button", { name: "再試行" })).toBeNull();
});

test("review2-f2 a failed final backup asks again before discarding the latest edits", async () => {
  const first = deferred();
  handlers["autosave.write"] = (p) => {
    if (p.text === "v1") return first.promise;
    throw rpcError("io");
  };
  await openPage();
  typeInto("v1");
  fireEvent.click(row("記事B"));
  await vi.waitFor(() => { expect(calls("autosave.write")).toHaveLength(1); });
  typeInto("v2");
  first.resolve({ written: true, sizeBytes: 2 });

  const prompt = await screen.findByRole("dialog");
  fireEvent.click(within(prompt).getByRole("button", { name: "破棄" }));
  expect(await screen.findByText(/破棄すると編集中の内容は復元できず/)).toBeTruthy();
  expect(calls("articles.get")).toEqual([{ path: PATH_A }]);
  expect(editor().value).toBe("v2");
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "キャンセル" }));
  expect(editor().value).toBe("v2");
});

test("review2-f3 a conflict during save-and-leave keeps all callers waiting for the same decision", async () => {
  handlers["articles.save"] = () => { throw rpcError("conflict", { currentHash: "external" }); };
  const store = createEditorStore(new QueryClient());
  const actions = store.getState();
  await actions.requestSelect(PATH_A);
  actions.setText("v1");
  const route = actions.requestLeave();
  const close = actions.requestLeave();
  await vi.waitFor(() => { expect(store.getState().dialog?.kind).toBe("leave"); });
  const saveAndLeave = actions.leaveSave();
  await vi.waitFor(() => { expect(store.getState().dialog?.kind).toBe("conflict"); });

  let resolved = false;
  void route.then(() => { resolved = true; });
  await settle();
  expect(resolved).toBe(false);
  actions.setText("v2");
  handlers["articles.save"] = () => ({ ...ref(PATH_A, "hA2"), changed: true, parseError: null });
  await actions.conflictOverwrite();

  expect(await Promise.all([route, close])).toEqual([true, true]);
  await saveAndLeave;
  expect(calls("articles.save").at(-1)).toEqual({ path: PATH_A, text: "v2", baseHash: "external" });
});

// 最終レビュー(異系統)の指摘の回帰テスト。テスト名の final-fN が指摘番号。
test("final-f1 Ctrl+S while the unsaved-changes dialog is open does not save after Cancel", async () => {
  await openPage();
  typeInto(TEXT_A + "追記");
  fireEvent.click(row("記事B"));
  const dialog = await screen.findByRole("dialog");
  expect(fireEvent.keyDown(dialog, { key: "s", ctrlKey: true })).toBe(false);
  fireEvent.click(within(dialog).getByRole("button", { name: "キャンセル" }));
  await vi.waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
  await settle();
  await settle();
  expect(calls("articles.save")).toEqual([]);
  expect(editor().value).toBe(TEXT_A + "追記");
  expect(screen.getByText("未保存")).toBeTruthy();
});

test("final-f2 key repeat and a second Ctrl+S with the same text do not queue another write", async () => {
  const first = deferred();
  handlers["articles.save"] = () => first.promise;
  await openPage();
  typeInto(TEXT_A + "追記");
  ctrlS();
  await vi.waitFor(() => { expect(calls("articles.save")).toHaveLength(1); });

  expect(ctrlS({ repeat: true })).toBe(false);
  ctrlS();
  first.resolve({ ...ref(PATH_A, "hA2"), changed: true, parseError: null });
  await vi.waitFor(() => { expect(screen.queryByText("未保存")).toBeNull(); });
  await settle();
  expect(calls("articles.save")).toEqual([{ path: PATH_A, text: TEXT_A + "追記", baseHash: "hA" }]);
});

test("final-f3 Ctrl+S reported as an IME Process key saves the committed text on compositionend", async () => {
  await openPage();
  fireEvent.compositionStart(editor());
  typeInto(TEXT_A + "へんかん");
  expect(fireEvent.keyDown(editor(), { key: "Process", code: "KeyS", ctrlKey: true, isComposing: true })).toBe(false);
  typeInto(TEXT_A + "変換");
  fireEvent.compositionEnd(editor());

  await vi.waitFor(() => { expect(calls("articles.save")).toEqual([{ path: PATH_A, text: TEXT_A + "変換", baseHash: "hA" }]); });
  await vi.waitFor(() => { expect(screen.queryByText("未保存")).toBeNull(); });
});

test.each([
  { name: "final2-f1 saves A after Cancel", choice: "キャンセル", stays: true, saves: true, fails: false },
  { name: "writes only once after Save", choice: "保存", stays: false, saves: true, fails: false },
  { name: "drops the shortcut after a failed Save", choice: "保存", stays: true, saves: true, fails: true },
  { name: "drops the shortcut after Discard", choice: "破棄", stays: false, saves: false, fails: false },
])("$name when Ctrl+S is pressed during the pre-dialog backup", async ({ choice, stays, saves, fails }) => {
  const backup = deferred();
  const text = TEXT_A + "追記";
  handlers["autosave.write"] = () => backup.promise;
  if (fails) handlers["articles.save"] = () => { throw rpcError("io"); };
  await openPage();
  typeInto(text);
  fireEvent.click(row("記事B"));
  await vi.waitFor(() => { expect(calls("autosave.write")).toEqual([{ path: PATH_A, text }]); });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(ctrlS()).toBe(false);
  expect(calls("articles.save")).toEqual([]);

  backup.resolve({ written: true, sizeBytes: 1 });
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("button", { name: choice }));
  await vi.waitFor(() => {
    expect(editor().value).toBe(stays ? text : TEXT_B);
    expect(calls("articles.save")).toHaveLength(saves ? 1 : 0);
    if (fails) expect(screen.getByText("未保存")).toBeTruthy();
    else expect(screen.queryByText("未保存")).toBeNull();
  });
  await settle();
  expect(calls("articles.save")).toEqual(saves ? [{ path: PATH_A, text, baseHash: "hA" }] : []);
});

test("final2-f2 Ctrl+S uses the produced key outside IME composition", async () => {
  await openPage();
  const text = TEXT_A + "追記";
  typeInto(text);
  expect(ctrlS({ key: "o", code: "KeyS" })).toBe(true);
  await settle();
  expect(calls("articles.save")).toEqual([]);
  expect(ctrlS({ key: "s", code: "KeyO" })).toBe(false);
  await vi.waitFor(() => { expect(calls("articles.save")).toEqual([{ path: PATH_A, text, baseHash: "hA" }]); });
});

test("final2-f3 Ctrl+S in the New Article title field is prevented without saving", async () => {
  await openPage();
  const text = TEXT_A + "追記";
  typeInto(text);
  fireEvent.click(screen.getByRole("button", { name: "新規作成" }));
  const dialog = screen.getByRole("dialog", { name: "新しい記事" });
  const title = within(dialog).getByRole("textbox", { name: "タイトル" });
  expect(fireEvent.keyDown(title, { key: "s", code: "KeyS", ctrlKey: true })).toBe(false);
  fireEvent.click(within(dialog).getByRole("button", { name: "キャンセル" }));
  await settle();
  expect(calls("articles.save")).toEqual([]);
  expect(editor().value).toBe(text);
  expect(screen.getByText("未保存")).toBeTruthy();
});
