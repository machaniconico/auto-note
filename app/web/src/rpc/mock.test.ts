import { beforeEach, expect, test } from "vitest";
import { mockRpc, resetMockArticles, setMockArticleUnreadable } from "./mock";

type Any = Record<string, never> & Record<string, unknown>;
const call = (method: string, params: Record<string, unknown> = {}) => mockRpc(method, params) as Promise<Any>;

beforeEach(() => {
  resetMockArticles();
});

test("review-f12 the browser mock lists, opens, saves and creates articles in memory", async () => {
  const list = await call("articles.list", { query: "", status: "all" });
  const items = list.items as unknown as { path: string; title: string; error: unknown }[];
  expect(items.length).toBeGreaterThan(0);
  const path = items[0]?.path ?? "";
  expect(items[0]?.error).toBeNull();

  const article = await call("articles.get", { path });
  expect(article).toMatchObject({ path, parseError: null, autosave: { restorable: false } });
  const saved = await call("articles.save", { path, text: `${String(article.text)}追記\n`, baseHash: article.hash });
  expect(saved.hash).not.toBe(article.hash);
  await expect(call("articles.save", { path, text: "x", baseHash: article.hash })).rejects.toMatchObject({
    kind: "conflict",
    details: { currentHash: saved.hash },
  });

  const created = await call("articles.create", { title: "新しい記事" });
  expect(created.path).toBe("articles/新しい記事.md");
  const after = await call("articles.list", { query: "新しい", status: "all" });
  expect(after).toMatchObject({ total: 1, totalAll: 2 });
});

test("review-f12 the browser mock supports autosave, history and preview", async () => {
  const { items } = await call("articles.list");
  const path = (items as unknown as { path: string }[])[0]?.path ?? "";
  const article = await call("articles.get", { path });

  await call("autosave.write", { path, text: "退避" });
  expect(await call("autosave.read", { path })).toMatchObject({ exists: true, text: "退避" });
  expect((await call("articles.get", { path })).autosave).toMatchObject({ restorable: true });
  expect(await call("autosave.clear", { path })).toEqual({ cleared: true });

  await call("articles.save", { path, text: "---\ntitle: t\n---\n\n新しい本文\n", baseHash: article.hash });
  const history = await call("history.list", { path, ensureDir: true });
  const revisions = history.revisions as unknown as { id: string; label: string }[];
  expect(revisions).toHaveLength(1);
  const id = revisions[0]?.id ?? "";
  expect(await call("history.read", { path, id })).toEqual({ id, text: article.text });
  await call("history.restore", { path, id });
  expect((await call("articles.get", { path })).text).toBe(article.text);

  expect(await call("preview.render", { path, text: "---\ntitle: 題\n---\n\n本文\n" })).toMatchObject({
    title: "題",
    bodyMarkdown: "\n本文\n",
    issues: [],
  });
  expect(await call("preview.render", { path, text: "---\ntitle: 題\n---\n" })).toMatchObject({
    issues: null,
    parseError: { reason: "empty_body" },
  });
});

test("the browser mock reports unreadable files as io rows and io get errors", async () => {
  const { items } = await call("articles.list");
  const path = (items as unknown as { path: string }[])[0]?.path ?? "";
  setMockArticleUnreadable(path, true);
  expect(((await call("articles.list")).items as unknown as { error: unknown }[])[0]?.error).toMatchObject({ reason: "io" });
  await expect(call("articles.get", { path })).rejects.toMatchObject({ kind: "io", retryable: true });
  setMockArticleUnreadable(path, false);
  expect(await call("articles.get", { path })).toMatchObject({ path });
});
