import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ArticlesPage } from "@/features/articles/ArticlesPage";
import { SAVE_FIRST_GUIDANCE } from "@/features/checks/ArticleCheckTools";
import { mockRpc, resetMockArticles } from "@/rpc/mock";

vi.mock("@/rpc/mock", { spy: true });
vi.mock("@/lib/opener", () => ({ openPath: vi.fn() }));

beforeEach(() => {
  vi.clearAllMocks();
  resetMockArticles();
});

afterEach(cleanup);

const PATH = "articles/サンプル記事.md";

async function openArticle() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ArticlesPage /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: /サンプル記事/ }));
  return await screen.findByLabelText<HTMLTextAreaElement>("エディタ");
}

const hashOf = async () => ((await mockRpc("articles.get", { path: PATH })) as { hash: string }).hash;
const callsOf = (method: string) => vi.mocked(mockRpc).mock.calls.filter(([name]) => name === method);

test("meta edit dialog validates title and sends baseHash", async () => {
  await openArticle();
  const hash = await hashOf();
  fireEvent.click(screen.getByRole("button", { name: "メタ編集" }));
  const dialog = await screen.findByRole("dialog");
  const title = within(dialog).getByLabelText<HTMLInputElement>("タイトル");
  expect(title.value).toBe("サンプル記事");

  fireEvent.change(title, { target: { value: "   " } });
  expect(within(dialog).getByText("タイトルを入力してください。")).toBeTruthy();
  expect(within(dialog).getByRole<HTMLButtonElement>("button", { name: "保存" }).disabled).toBe(true);

  fireEvent.change(title, { target: { value: " 新しい題 " } });
  fireEvent.change(within(dialog).getByLabelText("タグ(カンマ区切り)"), { target: { value: "a, b" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "保存" }));

  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
  expect(callsOf("articles.updateMeta")[0]?.[1]).toEqual({
    path: PATH, baseHash: hash, title: "新しい題", summary: "", tags: "a, b", cover: "",
  });
  // 未保存の編集がないので、store 経由で読み直されてエディタに反映される。
  await waitFor(() => { expect(screen.getByLabelText<HTMLTextAreaElement>("エディタ").value).toContain("新しい題"); });
});

test("meta edit with unsaved edits asks to save first instead of opening", async () => {
  const editor = await openArticle();
  fireEvent.change(editor, { target: { value: `${editor.value}追記` } });
  fireEvent.click(screen.getByRole("button", { name: "メタ編集" }));

  expect(await screen.findByText(SAVE_FIRST_GUIDANCE)).toBeTruthy();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(callsOf("articles.updateMeta")).toHaveLength(0);
  expect(callsOf("articles.get")).toHaveLength(1);
  expect(screen.getByLabelText<HTMLTextAreaElement>("エディタ").value).toContain("追記");
});

test("conflict on meta edit shows reload guidance", async () => {
  const editor = await openArticle();
  // 画面の知らない間に記事ファイルが書き換えられた状態にする。
  await mockRpc("articles.save", { path: PATH, text: `${editor.value}外部の変更`, baseHash: await hashOf() });
  fireEvent.click(screen.getByRole("button", { name: "メタ編集" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("button", { name: "保存" }));

  const guidance = await screen.findByText(/別の場所で書き換えられたため/);
  expect(guidance.closest('[role="alert"]')).toBeTruthy();
  expect(screen.queryByRole("dialog")).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "読み込む" }));
  await waitFor(() => { expect(screen.getByLabelText<HTMLTextAreaElement>("エディタ").value).toContain("外部の変更"); });
});

test("image insert puts markdown at cursor and marks dirty", async () => {
  const editor = await openArticle();
  const before = editor.value;
  editor.setSelectionRange(5, 5);
  fireEvent.click(screen.getByRole("button", { name: "画像挿入" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.change(within(dialog).getByLabelText("画像ファイルのパス"), { target: { value: "/home/user/pic.png" } });
  fireEvent.change(within(dialog).getByLabelText("代替テキスト"), { target: { value: "猫" } });
  fireEvent.click(within(dialog).getByLabelText("画像を最適化する"));
  fireEvent.click(within(dialog).getByRole("button", { name: "挿入" }));

  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
  const markdown = "![猫](サンプル記事-assets/pic.png)";
  expect(screen.getByLabelText<HTMLTextAreaElement>("エディタ").value).toBe(before.slice(0, 5) + markdown + before.slice(5));
  expect(screen.getByText("未保存")).toBeTruthy();
  expect(callsOf("images.insert")[0]?.[1]).toEqual({
    path: PATH, sourceAbsPath: "/home/user/pic.png", altText: "猫", optimize: true,
  });
  // 挿入しただけでは記事ファイルは変わらない。
  expect(callsOf("articles.save")).toHaveLength(0);
});

test("image insert rejects a non-image file with the sidecar error", async () => {
  await openArticle();
  fireEvent.click(screen.getByRole("button", { name: "画像挿入" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.change(within(dialog).getByLabelText("画像ファイルのパス"), { target: { value: "/home/user/doc.txt" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "挿入" }));

  expect(await within(dialog).findByRole("alert")).toBeTruthy();
  expect(screen.queryByText("未保存")).toBeNull();
});

test("article check buttons show the report text verbatim", async () => {
  await openArticle();
  fireEvent.click(screen.getByRole("button", { name: "選択記事チェック" }));
  const report = await screen.findByLabelText("チェック結果");
  expect(report.textContent).toContain(`Article check: ${PATH}`);
  expect(callsOf("check.article")[0]?.[1]).toEqual({ path: PATH });

  fireEvent.click(screen.getByRole("button", { name: "公開準備OKにする" }));
  await waitFor(() => { expect(callsOf("publishReady.mark")).toHaveLength(1); });
  await waitFor(() => { expect(callsOf("articles.get").length).toBeGreaterThan(1); });
});

test("articles-screen next check sends articleFocus", async () => {
  await openArticle();
  fireEvent.click(screen.getByRole("button", { name: "次を確認" }));
  await waitFor(() => { expect(callsOf("publishReady.runNext")).toHaveLength(1); });
  expect(callsOf("publishReady.runNext")[0]?.[1]).toEqual({ path: PATH, articleFocus: true });
});
