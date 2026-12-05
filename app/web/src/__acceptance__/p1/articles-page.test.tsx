/* eslint-disable @typescript-eslint/no-confusing-void-expression, @typescript-eslint/no-unnecessary-type-assertion, @typescript-eslint/prefer-promise-reject-errors, @typescript-eslint/restrict-template-expressions */
/**
 * P1 フロント受け入れテスト(SPEC docs/migration/p1-spec.md §9 の単体表、12 件)。実装者は編集禁止。
 *
 * このテストは次のモジュールとエクスポートを前提とする(実装はまだ無く、import の失敗で red になるのが正しい)。
 *   - `@/features/articles/ArticlesPage` の `export function ArticlesPage()`(props なし)
 *   - `@/lib/opener` の `openPath(absPath)` / `openExternal(url)`(テストは vi.mock で差し替える)
 *   - `@/rpc/mock` の偽サイドカー `mockRpc(method, params)`。`rpc()` が Tauri 外で `mockRpc(method, params)` を
 *     呼ぶ前提(現状は params を渡していないので、実装側で渡すように直す)。テストはこれを vi.mock で差し替える。
 *
 * 画面の契約(アクセシブルな名前。実装はこれに合わせる):
 *   - 記事一覧の各行: button。名前に記事の title を含む
 *   - エディタ: textbox「エディタ」。未保存の間だけ文字列「未保存」が画面にある
 *   - 絞り込み: textbox「検索」、combobox「状態」、button「絞り込み解除」
 *   - ダイアログ: role=dialog。切替確認は「保存」「破棄」「キャンセル」、競合は「読み込む」「上書き」「キャンセル」、
 *     復元提案は「復元」を含む文言と「はい」「いいえ」
 *   - 解析エラー・読み取り不可: role=alert。読み取り不可の文言は「読み取れ」を含む
 *   - プレビュー: region「プレビュー」。新規作成: button「新規作成」→ textbox「タイトル」→ button「作成」
 *   - button「ファイルを開く」「履歴フォルダ」
 *   - 別ルートへの移動の確認はルーターが要るため E2E(e2e_unsaved_guard)で見る。ここではウィンドウを閉じる
 *     操作を `beforeunload` で見る。
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi, type Mock } from "vitest";
import { ArticlesPage } from "@/features/articles/ArticlesPage";
import { openExternal, openPath } from "@/lib/opener";
import { toRpcError } from "@/rpc/error";
import { mockRpc } from "@/rpc/mock";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn(), isTauri: () => false }));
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
const META = { status: "draft", scheduled: "", tags: [], summary: "", cover: "", publishedAt: "", publishedUrl: "" };

let handlers: Record<string, Handler>;
let hashes: Record<string, string>;

function ref(path: string, name: string, hash: string) {
  return { path, name, absPath: `/proj/${path}`, hash, mtimeMs: 1000, sizeBytes: 10 };
}

function listItem(path: string, title: string, error: unknown = null) {
  return {
    path, name: path.split("/").pop(), mtimeMs: 1000, sizeBytes: 10, title, status: error ? null : "draft",
    scheduled: "", tags: [], summary: "", bodyChars: 10, issues: { errors: 0, warnings: 0 }, error,
  };
}

function rpcError(kind: string, details: Record<string, unknown> | null = null) {
  return toRpcError({ kind, message: `${kind} のエラー`, hint: null, retryable: false, traceId: "0".repeat(32), details });
}

function articleGet(path: string): unknown {
  const isA = path === PATH_A;
  return {
    ...ref(path, isA ? "記事A.md" : "記事B.md", hashes[path] ?? "h1"),
    text: isA ? TEXT_A : TEXT_B, newline: "lf", bom: false,
    meta: { title: isA ? "記事A" : "記事B", ...META }, parseError: null, autosave: NO_AUTOSAVE,
  };
}

function saveResult(path: string, hash: string): unknown {
  hashes[path] = hash;
  return { ...ref(path, "x.md", hash), changed: true, revisionId: null, autosaveCleared: true, meta: { title: "t", ...META }, parseError: null };
}

beforeEach(() => {
  hashes = {};
  handlers = {
    "articles.list": () => ({ items: [listItem(PATH_A, "記事A"), listItem(PATH_B, "記事B")], total: 2, totalAll: 2 }),
    "articles.get": (p) => articleGet(String(p.path)),
    "articles.save": (p) => saveResult(String(p.path), "h2"),
    "autosave.write": () => ({ written: true, cleared: false, sizeBytes: 1, updatedAtMs: 1 }),
    "autosave.clear": () => ({ cleared: true }),
    "autosave.read": () => ({ ...NO_AUTOSAVE, text: null }),
    "preview.render": (p) => ({
      title: "t", bodyMarkdown: String(p.text), tags: [], hashtags: "", summary: "", cover: "",
      stats: { bodyChars: 1, lines: 1, readingMinutes: 1 }, issues: [], parseError: null,
    }),
    "history.list": () => ({ revisions: [], dirAbsPath: "/proj/.auto-note/history/x" }),
    "articles.create": () => ref("articles/新記事.md", "新記事.md", "hn"),
  };
  fake.mockReset();
  fake.mockImplementation((method, params = {}) => {
    const handler = handlers[method];
    if (!handler) return Promise.reject(rpcError("not_found"));
    try {
      return Promise.resolve(handler(params));
    } catch (error) {
      return Promise.reject(error);
    }
  });
  vi.mocked(openPath).mockReset();
  vi.mocked(openExternal).mockReset();
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
});

afterEach(async () => {
  vi.useRealTimers();
  await act(() => {
    cleanup();
    return Promise.resolve();
  });
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function calls(method: string): Params[] {
  return fake.mock.calls.filter(([m]) => m === method).map(([, p]) => p ?? {});
}

function callIndex(method: string, nth = 0): number {
  const order = fake.mock.calls.map(([m]) => m);
  let seen = -1;
  for (let i = 0; i < order.length; i += 1) {
    if (order[i] === method && ++seen === nth) return i;
  }
  return -1;
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ArticlesPage />
    </QueryClientProvider>,
  );
}

async function openArticle(title: string, text: string): Promise<HTMLTextAreaElement> {
  fireEvent.click(await screen.findByRole("button", { name: new RegExp(title) }));
  const editor = (await screen.findByRole("textbox", { name: "エディタ" })) as HTMLTextAreaElement;
  await vi.waitFor(() => expect(editor.value).toBe(text));
  return editor;
}

function typeInto(editor: HTMLElement, value: string) {
  fireEvent.change(editor, { target: { value } });
}

async function flush(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

const dirtyMark = () => screen.queryByText("未保存");

test("editor marks dirty only when text differs from loaded text", async () => {
  renderPage();
  const editor = await openArticle("記事A", TEXT_A);
  expect(dirtyMark()).toBeNull();
  typeInto(editor, TEXT_A + "追記");
  expect(dirtyMark()).not.toBeNull();
  typeInto(editor, TEXT_A);
  expect(dirtyMark()).toBeNull();
});

test("ctrl+s saves with baseHash and clears dirty", async () => {
  renderPage();
  const editor = await openArticle("記事A", TEXT_A);
  typeInto(editor, TEXT_A + "1");
  const notPrevented = fireEvent.keyDown(editor, { key: "s", ctrlKey: true });
  expect(notPrevented).toBe(false);
  await vi.waitFor(() => expect(dirtyMark()).toBeNull());
  expect(calls("articles.save")).toEqual([{ path: PATH_A, text: TEXT_A + "1", baseHash: "h1" }]);
  typeInto(editor, TEXT_A + "2");
  fireEvent.keyDown(editor, { key: "s", ctrlKey: true });
  await vi.waitFor(() => expect(calls("articles.save")).toHaveLength(2));
  expect(calls("articles.save")[1]).toEqual({ path: PATH_A, text: TEXT_A + "2", baseHash: "h2" });
});

test("ctrl+s during IME composition saves committed text", async () => {
  renderPage();
  const editor = await openArticle("記事A", TEXT_A);
  fireEvent.compositionStart(editor);
  typeInto(editor, TEXT_A + "へんかん");
  fireEvent.keyDown(editor, { key: "s", ctrlKey: true, isComposing: true });
  typeInto(editor, TEXT_A + "変換");
  fireEvent.compositionEnd(editor);
  await vi.waitFor(() => expect(calls("articles.save")).toHaveLength(1));
  expect(calls("articles.save")[0]?.text).toBe(TEXT_A + "変換");
});

test("switching article with unsaved changes asks save/discard/cancel", async () => {
  const edited = TEXT_A + "編集";
  const start = async () => {
    renderPage();
    const editor = await openArticle("記事A", TEXT_A);
    typeInto(editor, edited);
    fireEvent.click(screen.getByRole("button", { name: /記事B/ }));
    const dialog = await screen.findByRole("dialog");
    return { editor, dialog };
  };

  // 確認の前に autosave.write が呼ばれ、保存 = save 成功後に移動する
  let { dialog } = await start();
  expect(calls("autosave.write")).toContainEqual({ path: PATH_A, text: edited });
  fireEvent.click(within(dialog).getByRole("button", { name: "保存" }));
  await vi.waitFor(() => expect((screen.getByRole("textbox", { name: "エディタ" }) as HTMLTextAreaElement).value).toBe(TEXT_B));
  expect(calls("articles.save")).toEqual([{ path: PATH_A, text: edited, baseHash: "h1" }]);
  cleanup();

  // 保存が失敗したら移動しない
  fake.mockClear();
  handlers["articles.save"] = () => {
    throw rpcError("io");
  };
  ({ dialog } = await start());
  fireEvent.click(within(dialog).getByRole("button", { name: "保存" }));
  await vi.waitFor(() => expect(calls("articles.save")).toHaveLength(1));
  expect((screen.getByRole("textbox", { name: "エディタ" }) as HTMLTextAreaElement).value).toBe(edited);
  expect(calls("articles.get").filter((p) => p.path === PATH_B)).toHaveLength(0);
  cleanup();

  // 破棄 = 移動(退避は消さない)
  fake.mockClear();
  handlers["articles.save"] = (p) => saveResult(String(p.path), "h2");
  ({ dialog } = await start());
  fireEvent.click(within(dialog).getByRole("button", { name: "破棄" }));
  await vi.waitFor(() => expect((screen.getByRole("textbox", { name: "エディタ" }) as HTMLTextAreaElement).value).toBe(TEXT_B));
  expect(calls("autosave.clear")).toHaveLength(0);
  expect(calls("articles.save")).toHaveLength(0);
  cleanup();

  // キャンセル = 選択を元に戻す
  fake.mockClear();
  ({ dialog } = await start());
  fireEvent.click(within(dialog).getByRole("button", { name: "キャンセル" }));
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect((screen.getByRole("textbox", { name: "エディタ" }) as HTMLTextAreaElement).value).toBe(edited);
  expect(dirtyMark()).not.toBeNull();
  cleanup();

  // ウィンドウを閉じる操作でも同じ確認が出る(未保存の間だけ止める)
  renderPage();
  const editor = await openArticle("記事A", TEXT_A);
  const clean = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(clean);
  expect(clean.defaultPrevented).toBe(false);
  typeInto(editor, edited);
  const dirty = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(dirty);
  expect(dirty.defaultPrevented).toBe(true);
});

test("conflict dialog offers reload, overwrite, cancel", async () => {
  const mine = TEXT_A + "自分";
  const conflict = (currentHash: string | null) => () => {
    throw rpcError("conflict", {
      baseHash: "h1", currentHash, currentMtimeMs: currentHash ? 2000 : null, currentSizeBytes: currentHash ? 20 : null,
    });
  };
  const start = async (currentHash: string | null) => {
    handlers["articles.save"] = conflict(currentHash);
    renderPage();
    const editor = await openArticle("記事A", TEXT_A);
    typeInto(editor, mine);
    fireEvent.keyDown(editor, { key: "s", ctrlKey: true });
    return { editor, dialog: await screen.findByRole("dialog") };
  };

  // 上書き = details.currentHash で再送
  let { dialog } = await start("h9");
  handlers["articles.save"] = (p) => saveResult(String(p.path), "h10");
  fireEvent.click(within(dialog).getByRole("button", { name: "上書き" }));
  await vi.waitFor(() => expect(calls("articles.save")).toHaveLength(2));
  expect(calls("articles.save")[1]).toEqual({ path: PATH_A, text: mine, baseHash: "h9" });
  cleanup();

  // 読み込む = 自分の text を autosave.write してから get し直す
  fake.mockClear();
  ({ dialog } = await start("h9"));
  const getsBefore = calls("articles.get").length;
  fireEvent.click(within(dialog).getByRole("button", { name: "読み込む" }));
  await vi.waitFor(() => expect(calls("articles.get").length).toBe(getsBefore + 1));
  expect(calls("autosave.write")).toContainEqual({ path: PATH_A, text: mine });
  expect(callIndex("autosave.write")).toBeLessThan(callIndex("articles.get", getsBefore));
  cleanup();

  // キャンセル = 未保存のまま
  fake.mockClear();
  ({ dialog } = await start("h9"));
  fireEvent.click(within(dialog).getByRole("button", { name: "キャンセル" }));
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect((screen.getByRole("textbox", { name: "エディタ" }) as HTMLTextAreaElement).value).toBe(mine);
  expect(dirtyMark()).not.toBeNull();
  cleanup();

  // currentHash が null なら削除の案内
  fake.mockClear();
  ({ dialog } = await start(null));
  expect(within(dialog).getByText(/ファイルが削除されています/)).toBeTruthy();
});

test("autosave fires 2s after last input, at most every 30s", async () => {
  renderPage();
  const editor = await openArticle("記事A", TEXT_A);
  vi.useFakeTimers();

  await flush(60_000);
  expect(calls("autosave.write")).toHaveLength(0);

  typeInto(editor, TEXT_A + "1");
  await flush(1_999);
  expect(calls("autosave.write")).toHaveLength(0);
  await flush(1);
  expect(calls("autosave.write")).toEqual([{ path: PATH_A, text: TEXT_A + "1" }]);

  // 入力が続く間は 30 秒ごと
  fake.mockClear();
  for (let second = 1; second <= 65; second += 1) {
    typeInto(editor, TEXT_A + `n${second}`);
    await flush(1_000);
    if (second === 29) expect(calls("autosave.write")).toHaveLength(0);
    if (second === 31) expect(calls("autosave.write")).toHaveLength(1);
    if (second === 61) expect(calls("autosave.write")).toHaveLength(2);
  }
  await flush(2_000);
  expect(calls("autosave.write")).toHaveLength(3);
  expect(calls("autosave.write")[2]).toEqual({ path: PATH_A, text: TEXT_A + "n65" });
});

test("restore offer appears when autosave.restorable", async () => {
  const restorable = { exists: true, sizeBytes: 12, updatedAtMs: 5000, newerThanArticle: true, restorable: true };
  const get = handlers["articles.get"] as Handler;
  handlers["articles.get"] = (p) => ({ ...(get(p) as object), autosave: p.path === PATH_A ? restorable : NO_AUTOSAVE });
  handlers["autosave.read"] = () => ({ ...restorable, text: "退避本文" });

  renderPage();
  fireEvent.click(await screen.findByRole("button", { name: /記事A/ }));
  let dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText(/復元/)).toBeTruthy();
  fireEvent.click(within(dialog).getByRole("button", { name: "はい" }));
  const editor = (await screen.findByRole("textbox", { name: "エディタ" })) as HTMLTextAreaElement;
  await vi.waitFor(() => expect(editor.value).toBe("退避本文"));
  expect(dirtyMark()).not.toBeNull();
  expect(calls("articles.save")).toHaveLength(0);
  cleanup();

  // いいえ = 同じ起動中は再提案しない
  renderPage();
  fireEvent.click(await screen.findByRole("button", { name: /記事A/ }));
  dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("button", { name: "いいえ" }));
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await openArticle("記事B", TEXT_B);
  fireEvent.click(screen.getByRole("button", { name: /記事A/ }));
  await vi.waitFor(() => expect((screen.getByRole("textbox", { name: "エディタ" }) as HTMLTextAreaElement).value).toBe(TEXT_A));
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("parse error shows banner but keeps editor usable", async () => {
  const get = handlers["articles.get"] as Handler;
  handlers["articles.get"] = (p) => ({ ...(get(p) as object), meta: null, parseError: { reason: "yaml", message: "YAML が壊れています" } });
  renderPage();
  const editor = await openArticle("記事A", TEXT_A);
  expect(screen.getByRole("alert")).toBeTruthy();
  typeInto(editor, TEXT_A + "直す");
  fireEvent.keyDown(editor, { key: "s", ctrlKey: true });
  await vi.waitFor(() => expect(calls("articles.save")).toHaveLength(1));
  cleanup();

  // article_parse / encoding は読み取り不可の案内を出し、エディタを開かない
  handlers["articles.get"] = () => {
    throw rpcError("article_parse", { reason: "encoding" });
  };
  renderPage();
  fireEvent.click(await screen.findByRole("button", { name: /記事A/ }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/読み取れ/);
  expect(screen.queryByRole("textbox", { name: "エディタ" })).toBeNull();
  cleanup();

  // 一覧の unsupported_location も同じ
  handlers["articles.get"] = (p) => articleGet(String(p.path));
  handlers["articles.list"] = () => ({
    items: [listItem("articles/sub/x.md", "x", { reason: "unsupported_location", message: "サブフォルダ" })], total: 1, totalAll: 1,
  });
  fake.mockClear();
  renderPage();
  fireEvent.click(await screen.findByRole("button", { name: /x/ }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/読み取れ/);
  expect(screen.queryByRole("textbox", { name: "エディタ" })).toBeNull();
  expect(calls("articles.get")).toHaveLength(0);
});

test("preview sanitizes html", async () => {
  handlers["preview.render"] = () => ({
    title: "t",
    bodyMarkdown: "<script>window.__pwned = 1</script>\n\n<img src=x onerror=\"window.__pwned = 2\">\n\n[悪](javascript:alert(1))\n\n本文",
    tags: [], hashtags: "", summary: "", cover: "", stats: { bodyChars: 1, lines: 1, readingMinutes: 1 }, issues: [], parseError: null,
  });
  renderPage();
  const editor = await openArticle("記事A", TEXT_A);
  vi.useFakeTimers();
  typeInto(editor, TEXT_A + "x");
  await flush(300);
  const preview = screen.getByRole("region", { name: "プレビュー" });
  expect(preview.textContent).toContain("本文");
  expect(document.querySelector("script")).toBeNull();
  expect(document.querySelector("[onerror]")).toBeNull();
  expect(document.querySelector('a[href^="javascript:" i]')).toBeNull();
  expect((window as unknown as { __pwned?: number }).__pwned).toBeUndefined();
});

test("filters call articles.list and clear resets both", async () => {
  renderPage();
  await screen.findByRole("button", { name: /記事A/ });
  fireEvent.change(screen.getByRole("textbox", { name: "検索" }), { target: { value: "abc" } });
  await vi.waitFor(() => expect(calls("articles.list").at(-1)).toMatchObject({ query: "abc" }));
  fireEvent.change(screen.getByRole("combobox", { name: "状態" }), { target: { value: "draft" } });
  await vi.waitFor(() => expect(calls("articles.list").at(-1)).toMatchObject({ query: "abc", status: "draft" }));
  fireEvent.click(screen.getByRole("button", { name: "絞り込み解除" }));
  await vi.waitFor(() => expect(calls("articles.list").at(-1)).toMatchObject({ query: "", status: "all" }));
  expect((screen.getByRole("textbox", { name: "検索" }) as HTMLInputElement).value).toBe("");
  expect((screen.getByRole("combobox", { name: "状態" }) as HTMLSelectElement).value).toBe("all");
});

test("test_preview_debounces_renders_markdown_and_opens_external_links", async () => {
  handlers["preview.render"] = (p) => ({
    title: "t", bodyMarkdown: "## 見出し\n\n**太字** [l](https://example.com)", tags: [], hashtags: "", summary: "", cover: "",
    stats: { bodyChars: 1, lines: 1, readingMinutes: 1 }, issues: [], parseError: null, echo: p.text,
  });
  renderPage();
  const editor = await openArticle("記事A", TEXT_A);
  vi.useFakeTimers();
  await flush(300);
  const baseline = calls("preview.render").length;

  typeInto(editor, TEXT_A + "1");
  await flush(100);
  typeInto(editor, TEXT_A + "12");
  await flush(100);
  typeInto(editor, TEXT_A + "123");
  await flush(299);
  expect(calls("preview.render")).toHaveLength(baseline);
  await flush(1);
  expect(calls("preview.render")).toHaveLength(baseline + 1);
  expect(calls("preview.render").at(-1)).toMatchObject({ path: PATH_A, text: TEXT_A + "123" });

  const preview = screen.getByRole("region", { name: "プレビュー" });
  expect(preview.querySelector("h2")?.textContent).toBe("見出し");
  expect(preview.querySelector("strong")?.textContent).toBe("太字");
  const link = preview.querySelector("a");
  expect(link?.textContent).toBe("l");
  const href = window.location.href;
  const notPrevented = fireEvent.click(link as HTMLElement);
  expect(notPrevented).toBe(false);
  expect(openExternal).toHaveBeenCalledTimes(1);
  expect(openExternal).toHaveBeenCalledWith("https://example.com");
  expect(window.location.href).toBe(href);
});

test("test_create_skips_default_editor_and_explicit_open_uses_rust_opener", async () => {
  const created = ref("articles/新記事.md", "新記事.md", "hn");
  let createdYet = false;
  handlers["articles.create"] = () => {
    createdYet = true;
    return created;
  };
  handlers["articles.list"] = () => ({
    items: [listItem(PATH_A, "記事A"), ...(createdYet ? [listItem(created.path, "新記事")] : [])],
    total: createdYet ? 2 : 1, totalAll: createdYet ? 2 : 1,
  });
  const get = handlers["articles.get"] as Handler;
  handlers["articles.get"] = (p) =>
    p.path === created.path
      ? { ...(get({ path: PATH_A }) as object), ...created, text: "---\ntitle: 新記事\n---\n\n本文\n", meta: { title: "新記事", ...META } }
      : get(p);

  renderPage();
  await screen.findByRole("button", { name: /記事A/ });
  fireEvent.click(screen.getByRole("button", { name: "新規作成" }));
  fireEvent.change(await screen.findByRole("textbox", { name: "タイトル" }), { target: { value: "新記事" } });
  fireEvent.click(screen.getByRole("button", { name: "作成" }));

  const editor = (await screen.findByRole("textbox", { name: "エディタ" })) as HTMLTextAreaElement;
  await vi.waitFor(() => expect(editor.value).toContain("新記事"));
  expect(calls("articles.create")).toHaveLength(1);
  expect(callIndex("articles.list", 1)).toBeGreaterThan(callIndex("articles.create"));
  expect(callIndex("articles.get")).toBeGreaterThan(callIndex("articles.list", 1));
  expect(calls("articles.get").at(-1)).toEqual({ path: created.path });
  expect(openPath).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("button", { name: "ファイルを開く" }));
  await vi.waitFor(() => expect(openPath).toHaveBeenCalledTimes(1));
  expect(openPath).toHaveBeenCalledWith(created.absPath);

  vi.mocked(openPath).mockClear();
  fireEvent.click(screen.getByRole("button", { name: "履歴フォルダ" }));
  await vi.waitFor(() => expect(openPath).toHaveBeenCalledTimes(1));
  expect(calls("history.list").at(-1)).toMatchObject({ path: created.path, ensureDir: true });
  expect(openPath).toHaveBeenCalledWith("/proj/.auto-note/history/x");
});
