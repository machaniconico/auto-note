import { execFileSync } from "node:child_process";
import { sidecarPython } from "./bridge.mjs";
import { expect, test } from "./fixtures";
import { editorOf, openArticle } from "./p1-helpers";

test("e2e_p2_check_article_text", async ({ page, project }) => {
  const path = "articles/inspect.md";
  await project.writeFile(path, "---\ntitle: 検査記事\n---\n\n本文  に空白を含む記事です。\n\n![画像](missing.png)\n");
  const expected = execFileSync(sidecarPython(), ["-c", `
from pathlib import Path
import sys
from auto_note.article import load_article
from auto_note.inspect import format_reports, inspect_article
from auto_note.settings import load_settings

article = load_article(Path(sys.argv[1]))
settings = load_settings(Path(sys.argv[2]))
report = inspect_article(article, append_tags=settings.append_tags_by_default)
sys.stdout.buffer.write(format_reports([report]).encode("utf-8"))
`, project.path(path), project.projectDir], {
    encoding: "utf8",
    env: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" },
  });

  await openArticle(page, "検査記事");
  await page.getByRole("button", { name: "選択記事チェック", exact: true }).click();
  const report = page.getByLabel("チェック結果").locator("pre");
  await expect(report).toBeVisible();
  expect(await report.textContent()).toBe(expected);
});

test("e2e_p2_meta_edit_roundtrip", async ({ page, project, sidecar }) => {
  const path = "articles/meta.md";
  const body = Buffer.from("\r\n  本文の先頭  \r\n末尾  \n\n", "utf8");
  const original = Buffer.concat([Buffer.from("---\r\ntitle: 元の題名\r\n---\r\n"), body]);
  await project.writeFile(path, original);
  const revisions = async () => ((await sidecar.rpc("history.list", { path })) as {
    revisions: { id: string; label: string }[];
  }).revisions;
  const before = await revisions();

  const title = "新しい題名";
  const summary = "要約の一行目\n要約の二行目";
  await openArticle(page, "元の題名");
  await page.getByRole("button", { name: "メタ編集", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "メタ編集" });
  await dialog.getByLabel("タイトル").fill(title);
  await dialog.getByLabel("要約").fill(summary);
  await dialog.getByLabel("タグ(カンマ区切り)").fill("記録, 習慣");
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(editorOf(page)).toHaveValue(new RegExp(title));

  const disk = await project.readFile(path);
  const delimiter = Buffer.from("\r\n---\r\n");
  const end = disk.indexOf(delimiter);
  expect(end).toBeGreaterThan(0);
  expect(disk.subarray(end + delimiter.length)).toEqual(body);
  expect(await sidecar.rpc("preview.render", { path, text: disk.toString("utf8") })).toMatchObject({
    title, summary, tags: ["記録", "習慣"],
  });

  const previousIds = new Set(before.map(({ id }) => id));
  const after = await revisions();
  expect(after).toHaveLength(before.length + 1);
  expect(after.filter(({ id }) => !previousIds.has(id))).toEqual([expect.objectContaining({ label: "before-meta" })]);
});

test("e2e_p2_mark_blocked", async ({ page, project }) => {
  const path = "articles/scheduled.md";
  const original = Buffer.from("---\ntitle: 予約記事\nstatus: scheduled\n---\n\n予約日時がまだ設定されていない記事です。\n");
  await project.writeFile(path, original);

  await openArticle(page, "予約記事");
  await page.getByRole("button", { name: "公開準備OKにする", exact: true }).click();
  const report = page.getByLabel("チェック結果");
  await expect(report).toHaveAttribute("data-tone", "error");
  await expect(report).toContainText("Verdict: BLOCKED");
  await expect(report).toContainText("[NG] workflow: status is scheduled but scheduled is empty");
  expect(await project.readFile(path)).toEqual(original);
});
