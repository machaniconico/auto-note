import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ArticlesPage } from "@/features/articles/ArticlesPage";
import { openPath } from "@/lib/opener";
import { toRpcError } from "@/rpc/error";
import { mockRpc } from "@/rpc/mock";
import { ImageDialog } from "./ImageDialog";
import { ChecksPage } from "./ChecksPage";
import { dispatchNextAction } from "./next-action";

// 総点検(P2 フロントエンド)の指摘 f1〜f9 の回帰テスト。
const env = vi.hoisted(() => ({ tauri: false }));
vi.mock("@tauri-apps/api/core", () => ({ isTauri: () => env.tauri, invoke: vi.fn() }));
vi.mock("@tauri-apps/plugin-dialog", () => ({ open: vi.fn(() => Promise.resolve(null)) }));
vi.mock("@/rpc/mock", { spy: true });
vi.mock("@/lib/opener", () => ({ openPath: vi.fn() }));

// spy の本体とは別のインスタンスなので、状態はこちらだけを使う。
const actual = await vi.importActual<typeof import("@/rpc/mock")>("@/rpc/mock");

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(mockRpc).mockImplementation(actual.mockRpc);
  env.tauri = false;
  actual.resetMockArticles();
});

afterEach(cleanup);

const PATH = "articles/サンプル記事.md";
const OTHER = "articles/other.md";

function deferred() {
  let release!: () => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<void>((resolve, fail) => { release = resolve; reject = fail; });
  return { promise, release, reject };
}

/** `method` の次の呼び出しを、release されるまで本物の偽サイドカーへ渡さない。 */
function hold(method: string) {
  const gate = deferred();
  vi.mocked(mockRpc).mockImplementation((name, params) => {
    if (name !== method) return actual.mockRpc(name, params);
    vi.mocked(mockRpc).mockImplementation(actual.mockRpc);
    return gate.promise.then(() => actual.mockRpc(name, params));
  });
  return gate;
}

const callsOf = (method: string) => vi.mocked(mockRpc).mock.calls.filter(([name]) => name === method);
const hashOf = async (path = PATH) => ((await actual.mockRpc("articles.get", { path })) as { hash: string }).hash;
const textOf = async (path = PATH) => ((await actual.mockRpc("articles.get", { path })) as { text: string }).text;

async function writeArticle(path: string, text: string) {
  const files = (await actual.mockRpc("articles.list", {})) as { items: { path: string }[] };
  const exists = files.items.some((item) => item.path === path);
  await actual.mockRpc("articles.save", { path, text, baseHash: exists ? await hashOf(path) : null });
}

async function openArticle(name: RegExp = /サンプル記事/) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ArticlesPage /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name }));
  return await screen.findByLabelText<HTMLTextAreaElement>("エディタ");
}

test("p2rev-f1 meta edit reads its values and baseHash from the saved version after an in-flight save", async () => {
  const editor = await openArticle();
  fireEvent.change(editor, { target: { value: editor.value.replace("title: サンプル記事", "title: 新しい題") } });
  const save = hold("articles.save");
  fireEvent.click(screen.getByRole("button", { name: "保存" }));
  await waitFor(() => { expect(callsOf("articles.save")).toHaveLength(1); });
  fireEvent.click(screen.getByRole("button", { name: "メタ編集" }));
  save.release();

  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByLabelText<HTMLInputElement>("タイトル").value).toBe("新しい題");
  fireEvent.change(within(dialog).getByLabelText("要約"), { target: { value: "要約" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "保存" }));
  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });

  expect(callsOf("articles.updateMeta")).toHaveLength(1);
  expect(await textOf()).toContain("新しい題");
  expect(await textOf()).toContain("summary: 要約");
});

test("p2rev-f1 meta submit is disabled while the editor has unsaved edits", async () => {
  await openArticle();
  fireEvent.click(screen.getByRole("button", { name: "メタ編集" }));
  const dialog = await screen.findByRole("dialog");
  const editor = screen.getByLabelText<HTMLTextAreaElement>("エディタ");
  fireEvent.change(editor, { target: { value: `${editor.value}追記` } });

  expect(within(dialog).getByRole<HTMLButtonElement>("button", { name: "保存" }).disabled).toBe(true);
  fireEvent.submit(dialog.querySelector("form") as HTMLFormElement);
  await Promise.resolve();
  expect(callsOf("articles.updateMeta")).toHaveLength(0);
});

test("p2rev-f2 a late meta preview of article A is not applied after switching to B", async () => {
  await writeArticle(OTHER, "---\ntitle: 記事B\nstatus: draft\n---\n\nB の本文です。十分な長さの本文にしておきます。\n");
  await openArticle();
  // プレビュー欄の描画が済んでから、メタ編集の preview.render だけを止める。
  await waitFor(() => { expect(callsOf("preview.render").length).toBeGreaterThan(0); });
  const seen = callsOf("preview.render").length;
  const preview = hold("preview.render");
  fireEvent.click(screen.getByRole("button", { name: "メタ編集" }));
  await waitFor(() => { expect(callsOf("preview.render")).toHaveLength(seen + 1); });
  fireEvent.click(screen.getByRole("button", { name: /other/ }));
  preview.release();

  await waitFor(() => { expect(screen.getByLabelText<HTMLTextAreaElement>("エディタ").value).toContain("記事B"); });
  await new Promise((resolve) => setTimeout(resolve, 20));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(callsOf("articles.updateMeta")).toHaveLength(0);
});

test("p2rev-f2 a late report of article A is not shown for B", async () => {
  await writeArticle(OTHER, "---\ntitle: 記事B\nstatus: draft\n---\n\nB の本文です。十分な長さの本文にしておきます。\n");
  await openArticle();
  const report = hold("check.article");
  fireEvent.click(screen.getByRole("button", { name: "選択記事チェック" }));
  await waitFor(() => { expect(callsOf("check.article")).toHaveLength(1); });
  fireEvent.click(screen.getByRole("button", { name: /other/ }));
  await waitFor(() => { expect(screen.getByLabelText<HTMLTextAreaElement>("エディタ").value).toContain("記事B"); });
  report.release();

  await new Promise((resolve) => setTimeout(resolve, 20));
  expect(screen.queryByLabelText("チェック結果")).toBeNull();
});

const OTHER_TEXT = "---\ntitle: 記事B\nstatus: draft\n---\n\nB の本文です。十分な長さの本文にしておきます。\n";

function mockHelperChecks(delayed?: ReturnType<typeof deferred>) {
  vi.mocked(mockRpc).mockImplementation(async (name, params) => {
    const { path } = params as { path: string };
    if (name === "publishReady.runNext") {
      return { action: { id: "openHelper", params: { absPath: `/mock/${path}.html` } } };
    }
    if (name === "publishReady.check") {
      if (path === PATH) await delayed?.promise;
      return { text: path, level: "warning", verdict: "CHECK", items: [] };
    }
    return actual.mockRpc(name, params);
  });
}

test("p2rev2-f1 a late helper safety check cannot replace the current confirmation", async () => {
  await writeArticle(OTHER, OTHER_TEXT);
  const first = deferred();
  mockHelperChecks(first);
  await openArticle();
  const next = screen.getByRole<HTMLButtonElement>("button", { name: "次を確認" });
  fireEvent.click(next);
  await waitFor(() => { expect(callsOf("publishReady.check")).toHaveLength(1); });

  fireEvent.click(screen.getByRole("button", { name: /other/ }));
  await waitFor(() => { expect(next.disabled).toBe(false); });
  fireEvent.click(next);
  const dialog = await screen.findByRole("dialog", { name: "投稿前確認" });
  expect(next.disabled).toBe(true);

  await act(() => { first.release(); return first.promise; });
  fireEvent.click(within(dialog).getByRole("button", { name: "はい" }));
  await waitFor(() => { expect(next.disabled).toBe(false); });
  expect(openPath).toHaveBeenCalledExactlyOnceWith(`/mock/${OTHER}.html`);
});

test("p2rev2-f1 switching articles closes a pending helper confirmation", async () => {
  await writeArticle(OTHER, OTHER_TEXT);
  mockHelperChecks();
  await openArticle();
  fireEvent.click(screen.getByRole("button", { name: "次を確認" }));
  await screen.findByRole("dialog", { name: "投稿前確認" });

  fireEvent.click(screen.getByRole("button", { name: /other/ }));
  await waitFor(() => { expect(screen.getByLabelText<HTMLTextAreaElement>("エディタ").value).toBe(OTHER_TEXT); });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "次を確認" }).disabled).toBe(false);
  expect(openPath).not.toHaveBeenCalled();
});

test("p2rev2-f2 a delayed article report is dropped after selecting another row", async () => {
  await writeArticle(OTHER, OTHER_TEXT);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ChecksPage /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "更新" }));
  fireEvent.click(await screen.findByRole("button", { name: /サンプル記事/ }));
  const check = screen.getByRole("button", { name: "選択記事チェック" });
  const mark = screen.getByRole<HTMLButtonElement>("button", { name: "準備OKにする" });
  const report = hold("check.article");
  fireEvent.click(check);
  expect(mark.disabled).toBe(true);

  const other = screen.getByRole("button", { name: /記事B/ });
  fireEvent.click(other);
  expect(other.getAttribute("aria-current")).toBe("true");
  await act(() => { report.release(); return report.promise; });
  expect(screen.queryByLabelText("チェック結果")).toBeNull();

  fireEvent.click(check);
  expect((await screen.findByLabelText("チェック結果")).textContent).toContain(OTHER);
  fireEvent.click(mark);
  await waitFor(() => { expect(callsOf("publishReady.mark")).toHaveLength(1); });
  expect(callsOf("publishReady.mark")[0]?.[1]).toMatchObject({ path: OTHER });
});

test("p2rev-f3 a pending image insert cannot be dismissed or submitted twice, and its late error is shown", async () => {
  await openArticle();
  const insert = deferred();
  vi.mocked(mockRpc).mockImplementation((name, params) =>
    name === "images.insert" ? insert.promise.then(() => actual.mockRpc(name, params)) : actual.mockRpc(name, params));
  fireEvent.click(screen.getByRole("button", { name: "画像挿入" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.change(within(dialog).getByLabelText("画像ファイルのパス"), { target: { value: "/home/user/pic.png" } });
  const form = dialog.querySelector("form") as HTMLFormElement;
  fireEvent.submit(form);
  await waitFor(() => { expect(callsOf("images.insert")).toHaveLength(1); });

  fireEvent.keyDown(dialog, { key: "Escape" });
  expect(screen.getByRole("dialog")).toBe(dialog);
  fireEvent.submit(form);
  await Promise.resolve();
  expect(callsOf("images.insert")).toHaveLength(1);

  insert.reject(toRpcError({ kind: "io", message: "画像をコピーできませんでした", hint: null, retryable: true, traceId: "0".repeat(32), details: null }));
  expect(await within(dialog).findByText(/画像をコピーできませんでした/)).toBeTruthy();
  expect(screen.queryByText("未保存")).toBeNull();
});

test("p2rev-f4 the picker offers exactly the sidecar's image types", async () => {
  env.tauri = true;
  const { open } = await import("@tauri-apps/plugin-dialog");
  render(<ImageDialog optimizeDefault={false} onSubmit={() => Promise.resolve()} onCancel={() => undefined} />);
  fireEvent.click(screen.getByRole("button", { name: "ファイルを選択" }));
  await waitFor(() => { expect(open).toHaveBeenCalledTimes(1); });
  const options = vi.mocked(open).mock.calls[0]?.[0];
  expect(options?.filters).toEqual([{ name: "画像", extensions: ["png", "jpg", "jpeg", "gif", "webp", "svg"] }]);
});

test("p2rev-f4 an unchecked optimize box sends optimize false", async () => {
  await openArticle();
  fireEvent.click(screen.getByRole("button", { name: "画像挿入" }));
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByLabelText<HTMLInputElement>("画像を最適化する").checked).toBe(false);
  fireEvent.change(within(dialog).getByLabelText("画像ファイルのパス"), { target: { value: "/home/user/pic.jpg" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "挿入" }));
  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
  expect(callsOf("images.insert")[0]?.[1]).toMatchObject({ optimize: false });
});

test("p2rev-f5 mock mark refuses an article with a missing image and keeps its state", async () => {
  await writeArticle(PATH, "---\ntitle: サンプル記事\nstatus: draft\n---\n\n![x](missing.png) 本文がここにあります。十分な長さです。\n");
  const before = await textOf();
  const hash = await hashOf();
  const revisions = async () => ((await actual.mockRpc("history.list", { path: PATH })) as { revisions: { label: string }[] }).revisions;
  const count = (await revisions()).length;

  const result = (await actual.mockRpc("publishReady.mark", { path: PATH, baseHash: hash })) as { text: string; level: string; newHash: string };
  expect(result.level).toBe("error");
  expect(result.newHash).toBe(hash);
  expect(result.text).toContain("[NG] mark ready: not updated because blocking issues remain");
  expect(await textOf()).toBe(before);
  expect(await revisions()).toHaveLength(count);
  expect((await revisions()).some((revision) => revision.label === "before-status")).toBe(false);
});

test("p2rev-f6 mock image report and empty-body errors match the sidecar", async () => {
  const report = (await actual.mockRpc("images.check", { path: PATH })) as { text: string; level: string; missing: number };
  expect(report).toEqual({ text: "画像参照はありません。", level: "success", missing: 0 });

  await writeArticle(PATH, "---\ntitle: 空\nstatus: draft\n---\n");
  const failure = await actual.mockRpc("check.article", { path: PATH }).catch((cause: unknown) => toRpcError(cause));
  expect(failure).toMatchObject({ kind: "article_parse", details: { reason: "empty_body" } });
});

test("p2rev-f7 mock image insert rejects relative sources and names files like the sidecar", async () => {
  const relative = await actual.mockRpc("images.insert", { path: PATH, sourceAbsPath: "猫.png", altText: "" })
    .catch((cause: unknown) => toRpcError(cause));
  expect(relative).toMatchObject({ kind: "validation", details: { reason: "invalid_image_path" } });

  const bmp = await actual.mockRpc("images.insert", { path: PATH, sourceAbsPath: "/home/user/猫.bmp", altText: "" })
    .catch((cause: unknown) => toRpcError(cause));
  expect(bmp).toMatchObject({ kind: "validation", details: { reason: "invalid_image" } });

  expect(await actual.mockRpc("images.insert", { path: PATH, sourceAbsPath: "/home/user/猫.png", altText: "" }))
    .toEqual({ markdown: "![猫](サンプル記事-assets/image.png)", relativePath: "サンプル記事-assets/image.png" });
  expect(await actual.mockRpc("images.insert", { path: PATH, sourceAbsPath: "/home/user/猫.png", altText: " 猫の写真 " }))
    .toEqual({ markdown: "![猫の写真](サンプル記事-assets/image-2.png)", relativePath: "サンプル記事-assets/image-2.png" });
});

test("p2rev-f8 mock meta edit normalizes tags like parse_tags", async () => {
  await actual.mockRpc("articles.updateMeta", {
    path: PATH, baseHash: await hashOf(), title: "サンプル記事", summary: "", tags: "#a #b, a、b, ,  c , a", cover: "",
  });
  const preview = (await actual.mockRpc("preview.render", { path: PATH, text: await textOf() })) as { tags: string[] };
  expect(preview.tags).toEqual(["a", "b", "a、b", "c"]);
});

test("p2rev-f9 openHelper asks before opening when the publish check has NG, and stops on no", async () => {
  await writeArticle(PATH, "---\ntitle: サンプル記事\nstatus: draft\n---\n\n![x](missing.png) 本文がここにあります。十分な長さです。\n");
  await openArticle();
  const absPath = "/mock/auto-note/.auto-note/publish-ready/サンプル記事.html";
  vi.mocked(mockRpc).mockImplementation((name, params) => (name === "publishReady.runNext"
    ? Promise.resolve({ action: { id: "openHelper", params: { absPath } } })
    : actual.mockRpc(name, params)));
  fireEvent.click(screen.getByRole("button", { name: "次を確認" }));

  const dialog = await screen.findByRole("dialog", { name: "投稿前NG" });
  expect(dialog.querySelector(".confirm-message")?.textContent).toBe("投稿前チェックにNGがあります。\n\n"
    + "先に投稿準備パネルの「次を実行」で修正することをおすすめします。\n"
    + "それでも投稿ヘルパーを開きますか？");
  expect(callsOf("publishReady.check")[0]?.[1]).toEqual({ path: PATH, helper: false });
  expect((await screen.findByLabelText("チェック結果")).textContent).toContain("BLOCKED");
  fireEvent.click(within(dialog).getByRole("button", { name: "いいえ" }));

  expect(await screen.findByText("投稿ヘルパーを開かずに止めました")).toBeTruthy();
  expect(openPath).not.toHaveBeenCalled();
});

test("p2rev-f9 openHelper opens on pass, stops on a failed check, and asks on warnings", async () => {
  const action = { id: "openHelper", params: { absPath: "/p/x.html" } };
  const context = () => ({
    report: vi.fn(), editMeta: vi.fn(), mark: vi.fn(), notice: vi.fn(), path: PATH, show: vi.fn(),
    confirm: vi.fn(() => Promise.resolve(false)),
  });

  await writeArticle(PATH, "---\ntitle: サンプル記事\nstatus: ready\n---\n\n準備のできた記事の本文です。十分な長さがあります。\n");
  const pass = context();
  await dispatchNextAction(action, pass);
  expect(pass.confirm).not.toHaveBeenCalled();
  expect(openPath).toHaveBeenCalledExactlyOnceWith("/p/x.html");

  vi.mocked(openPath).mockClear();
  vi.mocked(mockRpc).mockImplementation((name, params) => (name === "publishReady.check"
    ? Promise.reject(toRpcError({ kind: "io", message: "x", hint: null, retryable: true, traceId: "0".repeat(32), details: null }))
    : actual.mockRpc(name, params)));
  const broken = context();
  await dispatchNextAction(action, broken);
  expect(broken.notice).toHaveBeenCalledExactlyOnceWith("投稿前チェックを通せないためヘルパーを開きません");
  expect(openPath).not.toHaveBeenCalled();

  vi.mocked(mockRpc).mockImplementation(actual.mockRpc);
  await writeArticle(PATH, "---\ntitle: サンプル記事\nstatus: draft\n---\n\n下書きの記事の本文です。十分な長さがあります。\n");
  const warn = context();
  await dispatchNextAction(action, warn);
  expect(warn.show).toHaveBeenCalledTimes(1);
  expect(warn.confirm).toHaveBeenCalledExactlyOnceWith(
    "投稿前確認",
    "投稿前チェックに確認項目があります。\n\n内容を確認したうえで投稿ヘルパーを開きますか？",
  );
  expect(warn.notice).toHaveBeenCalledExactlyOnceWith("確認項目を見直してください");
  expect(openPath).not.toHaveBeenCalled();
});
