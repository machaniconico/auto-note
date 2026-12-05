import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { openPath } from "@/lib/opener";
import { mockRpc, resetMockArticles } from "@/rpc/mock";
import { ArticlesPage } from "./ArticlesPage";

vi.mock("@/rpc/mock", { spy: true });
vi.mock("@/lib/opener", () => ({ openPath: vi.fn() }));

beforeEach(() => {
  vi.clearAllMocks();
  resetMockArticles();
});

afterEach(cleanup);

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ArticlesPage /></QueryClientProvider>);
}

test("csv export notifies file name", async () => {
  renderPage();
  fireEvent.click(screen.getByRole("button", { name: "CSV出力" }));

  const notice = await screen.findByText(/^記事CSVを出力しました: article-inventory-\d{8}-\d{6}\.csv$/);
  expect(notice.getAttribute("role")).toBe("status");
  expect(mockRpc).toHaveBeenCalledWith("articles.exportCsv", {});
  expect(openPath).not.toHaveBeenCalled();
});

test("double click exports once", async () => {
  renderPage();
  await screen.findByRole("button", { name: /サンプル記事/ });
  const name = "article-inventory-20261205-103000.csv";
  let complete = () => {};
  const promise = new Promise<{ name: string }>((resolve) => {
    complete = () => { resolve({ name }); };
  });
  vi.mocked(mockRpc).mockReturnValueOnce(promise);
  const csv = screen.getByRole<HTMLButtonElement>("button", { name: "CSV出力" });
  const dashboard = screen.getByRole<HTMLButtonElement>("button", { name: "ダッシュボード" });

  act(() => {
    csv.click();
    csv.click();
  });
  expect(csv.disabled).toBe(true);
  expect(dashboard.disabled).toBe(true);
  expect(vi.mocked(mockRpc).mock.calls.filter(([method]) => method === "articles.exportCsv")).toHaveLength(1);

  complete();
  await screen.findByText(`記事CSVを出力しました: ${name}`);
  expect(csv.disabled).toBe(false);
  expect(dashboard.disabled).toBe(false);
});

test("dashboard opens returned path", async () => {
  renderPage();
  await screen.findByRole("button", { name: /サンプル記事/ });
  const absPath = "/projects/記事プロジェクト/.auto-note/dashboard.html";
  vi.mocked(mockRpc).mockResolvedValueOnce({ absPath, relPath: ".auto-note/dashboard.html", count: 1 });
  fireEvent.click(screen.getByRole("button", { name: "ダッシュボード" }));

  await screen.findByText("ダッシュボードを開きました");
  expect(mockRpc).toHaveBeenCalledWith("articles.dashboard", {});
  expect(openPath).toHaveBeenCalledExactlyOnceWith(absPath);
});

test("no articles shows error", async () => {
  resetMockArticles({ empty: true });
  renderPage();
  for (const name of ["CSV出力", "ダッシュボード"]) {
    fireEvent.click(screen.getByRole("button", { name }));
    expect(within(await screen.findByRole("alert")).getByText("記事がありません。")).toBeTruthy();
  }
  expect(openPath).not.toHaveBeenCalled();
});

test.each(["articles.exportCsv", "articles.dashboard"])("%s rejects unexpected mock params", async (method) => {
  await expect(mockRpc(method, { extra: true })).rejects.toMatchObject({
    kind: "validation",
    details: { fields: [["extra"]] },
  });
});
