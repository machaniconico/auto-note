import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { takeOpenRequest } from "@/features/articles/open-request";
import { openPath } from "@/lib/opener";
import { mockRpc, resetMockArticles } from "@/rpc/mock";
import { ChecksPage } from "./ChecksPage";
import { dispatchNextAction } from "./next-action";
import type { Level } from "./types";

vi.mock("@/rpc/mock", { spy: true });
vi.mock("@/lib/opener", () => ({ openPath: vi.fn() }));

beforeEach(() => {
  vi.clearAllMocks();
  resetMockArticles();
  takeOpenRequest();
});

afterEach(cleanup);

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ChecksPage /></QueryClientProvider>);
}

const PATH = "articles/サンプル記事.md";

test("checks page shows report text verbatim", async () => {
  const text = "Quality checks\n  [OK]   indent と  二重空白\n\n\t末尾の空白  \n";
  vi.mocked(mockRpc).mockResolvedValueOnce({ text, level: "success", counts: { ok: 1, warn: 0, fail: 0 } });
  renderPage();
  fireEvent.click(screen.getByRole("button", { name: "品質チェック" }));

  const report = await screen.findByLabelText("チェック結果");
  const pre = report.querySelector("pre");
  expect(pre?.textContent).toBe(text);
  expect(pre?.className).toContain("report-text");
  expect(mockRpc).toHaveBeenCalledWith("quality.run", {});
});

test.each<[Level, string]>([
  ["success", "success"],
  ["info", "info"],
  ["warning", "warn"],
  ["error", "error"],
])("level maps to notify tone: %s", async (level, tone) => {
  vi.mocked(mockRpc).mockResolvedValueOnce({ text: "x", level });
  renderPage();
  fireEvent.click(screen.getByRole("button", { name: "アクションプラン" }));

  const report = await screen.findByLabelText("チェック結果");
  expect(report.getAttribute("data-tone")).toBe(tone);
  expect(report.className).toContain(`notice-${tone}`);
});

test("clear empties the report", async () => {
  renderPage();
  fireEvent.click(screen.getByRole("button", { name: "公開キュー" }));
  await screen.findByLabelText("チェック結果");
  fireEvent.click(screen.getByRole("button", { name: "クリア" }));
  expect(screen.queryByLabelText("チェック結果")).toBeNull();
});

test("review list selection shows its report and opens the article in the editor", async () => {
  renderPage();
  fireEvent.click(screen.getByRole("button", { name: "レビュー更新" }));
  const row = await screen.findByRole("button", { name: /サンプル記事/ });
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "本文を編集" }).disabled).toBe(true);

  fireEvent.click(row);
  const report = await screen.findByLabelText("チェック結果");
  expect(report.textContent).toContain(`Article review: ${PATH}`);
  expect(mockRpc).toHaveBeenCalledWith("review.article", { path: PATH });

  fireEvent.click(screen.getByRole("button", { name: "本文を編集" }));
  expect(takeOpenRequest()).toBe(PATH);
});

test("review detail selection shows the item message", async () => {
  renderPage();
  fireEvent.click(screen.getByRole("button", { name: "レビュー更新" }));
  fireEvent.click(await screen.findByRole("button", { name: /サンプル記事/ }));
  const detail = await screen.findByRole("button", { name: /mark ready/ });
  fireEvent.click(detail);
  expect((await screen.findAllByText(/状態が下書きです/)).length).toBeGreaterThan(0);
});

test("publish ready list selects an article and marks it ready", async () => {
  renderPage();
  fireEvent.click(screen.getByRole("button", { name: "更新" }));
  fireEvent.click(await screen.findByRole("button", { name: /サンプル記事/ }));
  fireEvent.click(screen.getByRole("button", { name: "準備OKにする" }));

  await waitFor(() => { expect(mockRpc).toHaveBeenCalledWith("publishReady.mark", expect.objectContaining({ path: PATH })); });
  const hash = ((await mockRpc("articles.get", { path: PATH })) as { hash: string }).hash;
  const call = vi.mocked(mockRpc).mock.calls.find(([method]) => method === "publishReady.mark");
  expect((call?.[1] as { baseHash: string }).baseHash).toMatch(/^[0-9a-f]{64}$/);
  expect(hash).not.toBe((call?.[1] as { baseHash: string }).baseHash);
});

test("publish ready next action opens the helper through openPath", async () => {
  const absPath = "/projects/p/.auto-note/publish-ready/a.html";
  renderPage();
  fireEvent.click(screen.getByRole("button", { name: "更新" }));
  fireEvent.click(await screen.findByRole("button", { name: /サンプル記事/ }));
  vi.mocked(mockRpc).mockResolvedValueOnce({ action: { id: "openHelper", params: { absPath } } });
  fireEvent.click(screen.getByRole("button", { name: "次を実行" }));

  // 下書きの記事は投稿前チェックに確認項目があるので、開く前に確かめる。
  const dialog = await screen.findByRole("dialog", { name: "投稿前確認" });
  expect(openPath).not.toHaveBeenCalled();
  fireEvent.click(within(dialog).getByRole("button", { name: "はい" }));
  await waitFor(() => { expect(openPath).toHaveBeenCalledExactlyOnceWith(absPath); });
});

test("checks-screen next action does not send articleFocus", async () => {
  renderPage();
  fireEvent.click(screen.getByRole("button", { name: "更新" }));
  fireEvent.click(await screen.findByRole("button", { name: /サンプル記事/ }));
  fireEvent.click(screen.getByRole("button", { name: "次を実行" }));
  await waitFor(() => { expect(vi.mocked(mockRpc).mock.calls.some(([name]) => name === "publishReady.runNext")).toBe(true); });
  const call = vi.mocked(mockRpc).mock.calls.find(([name]) => name === "publishReady.runNext");
  expect(call?.[1]).toEqual({ path: PATH });
});

test("no articles shows the validation error", async () => {
  resetMockArticles({ empty: true });
  renderPage();
  fireEvent.click(screen.getByRole("button", { name: "全体チェック" }));
  expect(await screen.findByRole("alert")).toBeTruthy();
});

test.each([
  ["articles.updateMeta", "editMeta"],
  ["check.article", "report"],
  ["review.article", "report"],
  ["publishReady.check", "report"],
  ["publishReady.generateHelper", "report"],
  ["publishReady.mark", "mark"],
  ["focusSchedule", "notice"],
  ["focusStatus", "notice"],
  ["unknown.id", "notice"],
])("publish ready next action dispatches %s", async (id, handler) => {
  const ctx = { report: vi.fn(), editMeta: vi.fn(), mark: vi.fn(), notice: vi.fn(), path: PATH, show: vi.fn(), confirm: vi.fn(() => Promise.resolve(true)) };
  const params = { path: PATH };
  await dispatchNextAction({ id, params }, ctx);

  for (const name of ["report", "editMeta", "mark", "notice"] as const) {
    expect(ctx[name]).toHaveBeenCalledTimes(name === handler ? 1 : 0);
  }
  if (handler === "report") expect(ctx.report).toHaveBeenCalledWith(id, params);
  expect(openPath).not.toHaveBeenCalled();
});

test("publish ready next action dispatches showReport", async () => {
  const ctx = { report: vi.fn(), editMeta: vi.fn(), mark: vi.fn(), notice: vi.fn(), path: PATH, show: vi.fn(), confirm: vi.fn(() => Promise.resolve(true)) };
  await dispatchNextAction({ id: "showReport", params: { method: "publishReady.check", path: PATH, helper: true } }, ctx);
  expect(ctx.report).toHaveBeenCalledExactlyOnceWith("publishReady.check", { path: PATH, helper: true });
  expect(ctx.notice).not.toHaveBeenCalled();
  await dispatchNextAction({ id: "showReport", params: { method: "review.improvementPlan", path: PATH, helper: true } }, ctx);
  expect(ctx.report).toHaveBeenLastCalledWith("review.improvementPlan", { path: PATH });
  await expect(dispatchNextAction({ id: "showReport", params: { method: "review.article", path: PATH } }, ctx)).rejects.toThrow("未対応");
  await expect(dispatchNextAction({ id: "showReport", params: { path: PATH } }, ctx)).rejects.toThrow();
  expect(ctx.report).toHaveBeenCalledTimes(2);
});

test("publish ready next action dispatches openHelper", async () => {
  const ctx = { report: vi.fn(), editMeta: vi.fn(), mark: vi.fn(), notice: vi.fn(), path: PATH, show: vi.fn(), confirm: vi.fn(() => Promise.resolve(true)) };
  await dispatchNextAction({ id: "openHelper", params: { absPath: "/p/.auto-note/helpers/x.html" } }, ctx);
  expect(openPath).toHaveBeenCalledExactlyOnceWith("/p/.auto-note/helpers/x.html");
});
