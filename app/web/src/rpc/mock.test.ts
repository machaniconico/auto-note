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

test("P2 reports preserve the sidecar result shape and error kinds for empty projects", async () => {
  resetMockArticles({ empty: true });
  for (const method of ["quality.run", "review.actionPlan", "publishReady.queue"]) {
    const { text, level } = await call(method);
    expect(typeof text).toBe("string");
    expect(typeof level).toBe("string");
  }
  for (const method of ["check.all", "images.checkAll"]) {
    await expect(call(method)).rejects.toMatchObject({ kind: "validation", details: { reason: "no_articles" } });
  }
  const params = { path: "articles/missing.md", baseHash: "0".repeat(64) };
  await expect(call("publishReady.mark", params)).rejects.toMatchObject({ kind: "not_found" });
  await expect(call("images.setCover", { ...params, relativePath: "cover.png" })).rejects.toMatchObject({ kind: "not_found" });
});

test("review2-f8 list retains io rows through both filters and validates list arguments", async () => {
  const path = "articles/サンプル記事.md";
  setMockArticleUnreadable(path, true);
  await expect(call("articles.list", { status: "published", query: "no match" })).resolves.toMatchObject({
    items: [{ path, title: "サンプル記事.md", status: null, bodyChars: null, issues: null, error: { reason: "io" } }],
    total: 1, totalAll: 1,
  });
  for (const params of [{ query: 42 }, { status: "archived" }, { sort: "bad" }, { limit: 1001 }, { offset: -1 }, { extra: true }]) {
    await expect(call("articles.list", params)).rejects.toMatchObject({ kind: "validation" });
  }
});

test("review2-f8 validates paths, history IDs, hashes and normalized UTF-8 sizes before mutation", async () => {
  const path = "articles/サンプル記事.md";
  const article = await call("articles.get", { path });
  const maxBytes = 4 * 1024 * 1024;
  const exact = "あ".repeat(Math.floor(maxBytes / 3)) + "x";
  await expect(call("autosave.write", { path, text: `\uFEFF${exact}` })).resolves.toMatchObject({
    sizeBytes: maxBytes, written: true,
  });

  const tooLarge = { kind: "validation", details: { reason: "too_large", maxBytes } };
  for (const method of ["autosave.write", "preview.render", "articles.save"]) {
    const params = { path, text: exact + "x", ...(method === "articles.save" && { baseHash: article.hash }) };
    await expect(call(method, params)).rejects.toMatchObject(tooLarge);
  }
  await expect(call("articles.create", { title: "x".repeat(maxBytes) })).rejects.toMatchObject(tooLarge);
  await expect(call("articles.create", { title: "x", template: "invalid" })).rejects.toMatchObject({
    kind: "validation", details: { reason: "unknown_template" },
  });
  await expect(call("articles.save", { path, text: "v2", baseHash: "bad" })).rejects.toMatchObject({ kind: "validation" });
  await expect(call("preview.render", { path: "articles/../a.md", text: "v2" })).rejects.toMatchObject({
    kind: "validation", details: { reason: "traversal" },
  });
  await expect(call("history.restore", { path, id: ".." })).rejects.toMatchObject({
    kind: "validation", details: { reason: "malformed_id" },
  });
  expect(await call("autosave.read", { path })).toMatchObject({ text: exact, restorable: true });
  expect(await call("articles.get", { path })).toMatchObject({ hash: article.hash, text: article.text });
  expect(await call("history.list", { path })).toMatchObject({ revisions: [] });
  expect(await call("articles.list")).toMatchObject({ totalAll: 1 });

  await expect(call("autosave.write", { path, text: "" })).resolves.toMatchObject({ sizeBytes: 0, written: true });
  expect(await call("autosave.read", { path })).toMatchObject({ text: "", restorable: false });
});
