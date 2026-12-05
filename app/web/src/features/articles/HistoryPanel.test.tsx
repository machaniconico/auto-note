import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi, type Mock } from "vitest";
import { mockRpc } from "@/rpc/mock";
import { ArticlesPage } from "./ArticlesPage";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn(), isTauri: () => false }));
vi.mock("@/rpc/mock", () => ({ mockRpc: vi.fn() }));
vi.mock("@/lib/opener", () => ({ openPath: vi.fn(), openExternal: vi.fn() }));

type Params = Record<string, unknown>;
const fake = mockRpc as unknown as Mock<(method: string, params?: Params) => Promise<unknown>>;

const PATH = "articles/記事A.md";
const CURRENT = "---\ntitle: 記事A\n---\n\n現在の本文\n";
const OLD = "---\ntitle: 記事A\n---\n\n古い本文\n";
const NO_AUTOSAVE = { exists: false, sizeBytes: 0, updatedAtMs: null, newerThanArticle: false, restorable: false };
const REF = { path: PATH, name: "記事A.md", absPath: `/proj/${PATH}`, hash: "h1", mtimeMs: 1000, sizeBytes: 10 };

let articleText: string;

function calls(method: string): Params[] {
  return fake.mock.calls.filter(([name]) => name === method).map(([, params]) => params ?? {});
}

beforeEach(() => {
  articleText = CURRENT;
  fake.mockImplementation((method, params) => {
    switch (method) {
      case "articles.list":
        return Promise.resolve({
          items: [{
            path: PATH, name: "記事A.md", mtimeMs: 1000, sizeBytes: 10, title: "記事A", status: "draft", scheduled: "",
            tags: [], summary: "", bodyChars: 10, issues: { errors: 0, warnings: 0 }, error: null,
          }],
          total: 1,
          totalAll: 1,
        });
      case "articles.get":
        return Promise.resolve({ ...REF, text: articleText, newline: "lf", bom: false, parseError: null, autosave: NO_AUTOSAVE });
      case "articles.save":
        return Promise.resolve({ ...REF, hash: "h2", changed: true, parseError: null });
      case "preview.render":
        return Promise.resolve({ title: "記事A", bodyMarkdown: "x", tags: [], issues: [], parseError: null });
      case "history.list":
        return Promise.resolve({
          revisions: [
            { id: "20261201-100000-save-記事A.md", label: "save", createdAtMs: 1_764_583_200_000, sizeBytes: 2048 },
            { id: "20261130-090000-before-restore-記事A.md", label: "before-restore", createdAtMs: 1_764_493_200_000, sizeBytes: 100 },
          ],
          dirAbsPath: "/proj/.auto-note/history/x",
        });
      case "history.read":
        return Promise.resolve({ id: params?.id, text: OLD });
      case "history.restore":
        articleText = OLD;
        return Promise.resolve({ ...REF, beforeRestoreId: "b" });
      default:
        return Promise.resolve({});
    }
  });
});

afterEach(() => {
  cleanup();
  fake.mockReset();
});

async function openPanel() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ArticlesPage />
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByRole("button", { name: /記事A/ }));
  await screen.findByRole("textbox", { name: "エディタ" });
  fireEvent.click(screen.getByRole("button", { name: "履歴" }));
  return screen.findByRole("region", { name: "履歴" });
}

test("履歴パネルにラベル・時刻・サイズが並び、選ぶと内容を表示する", async () => {
  const panel = await openPanel();
  expect(await within(panel).findByText("復元前")).toBeTruthy();
  expect(within(panel).getByText("保存")).toBeTruthy();
  expect(within(panel).getByText("2.0 KB")).toBeTruthy();
  expect(within(panel).getByText("100 B")).toBeTruthy();
  expect(calls("history.list").at(-1)).toMatchObject({ path: PATH });

  fireEvent.click(within(panel).getByRole("button", { name: /保存/ }));
  const text = await within(panel).findByLabelText("履歴の内容");
  expect(text.textContent).toContain("古い本文");
  expect(calls("history.read").at(-1)).toMatchObject({ path: PATH, id: "20261201-100000-save-記事A.md" });

  fireEvent.click(within(panel).getByRole("button", { name: "現在との差分" }));
  const diff = await within(panel).findByLabelText("現在との差分");
  expect(diff.textContent).toContain("- 古い本文");
  expect(diff.textContent).toContain("+ 現在の本文");
});

test("確認ダイアログで復元すると history.restore を呼び、記事を読み直して一覧を更新する", async () => {
  const panel = await openPanel();
  fireEvent.click(await within(panel).findByRole("button", { name: /保存/ }));
  await within(panel).findByLabelText("履歴の内容");
  fireEvent.click(within(panel).getByRole("button", { name: "この版を復元" }));
  expect(calls("history.restore")).toHaveLength(0);

  const dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("button", { name: "復元" }));

  await waitFor(() => { expect(calls("history.restore")).toHaveLength(1); });
  expect(calls("history.restore")[0]).toMatchObject({ path: PATH, id: "20261201-100000-save-記事A.md" });
  await waitFor(() => {
    expect(screen.getByRole<HTMLTextAreaElement>("textbox", { name: "エディタ" }).value).toBe(OLD);
  });
  await waitFor(() => { expect(calls("history.list").length).toBeGreaterThan(1); });
  expect(calls("articles.get").length).toBeGreaterThan(1);
});

test("確認ダイアログでキャンセルすると復元しない", async () => {
  const panel = await openPanel();
  fireEvent.click(await within(panel).findByRole("button", { name: /保存/ }));
  await within(panel).findByLabelText("履歴の内容");
  fireEvent.click(within(panel).getByRole("button", { name: "この版を復元" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("button", { name: "キャンセル" }));

  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
  expect(calls("history.restore")).toHaveLength(0);
  expect(screen.getByRole<HTMLTextAreaElement>("textbox", { name: "エディタ" }).value).toBe(CURRENT);
});

test("未保存の変更があるときは保存して復元でき、保存してから復元する", async () => {
  const panel = await openPanel();
  fireEvent.change(screen.getByRole("textbox", { name: "エディタ" }), { target: { value: `${CURRENT}追記` } });
  fireEvent.click(await within(panel).findByRole("button", { name: /保存/ }));
  await within(panel).findByLabelText("履歴の内容");
  fireEvent.click(within(panel).getByRole("button", { name: "この版を復元" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("button", { name: "保存して復元" }));

  await waitFor(() => { expect(calls("history.restore")).toHaveLength(1); });
  const order = fake.mock.calls.map(([name]) => name);
  expect(order.indexOf("articles.save")).toBeGreaterThan(-1);
  expect(order.indexOf("articles.save")).toBeLessThan(order.lastIndexOf("history.restore"));
});
