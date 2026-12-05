import { utimes } from "node:fs/promises";
import { expect, test } from "./fixtures";
import { dirtyMark, editorOf, openArticle, typeAtEnd } from "./p1-helpers";

test("e2e_list_edit_save_reload", async ({ page, project }) => {
  const original = "---\r\ntitle: CRLF記事\r\n---\r\n\r\n本文1行目\r\n";
  await project.writeFile("articles/crlf.md", Buffer.from(original, "utf8"));
  await project.writeFile("articles/other.md", "---\ntitle: 別の記事\n---\n\n本文\n");
  // 別の記事の方を新しくして、保存前は CRLF の記事が先頭に来ないようにする。
  await utimes(project.path("articles/crlf.md"), new Date(2020, 0, 1), new Date(2020, 0, 1));
  await utimes(project.path("articles/other.md"), new Date(2025, 0, 1), new Date(2025, 0, 1));

  await page.goto("/#/articles");
  const rows = page.getByRole("button", { name: /CRLF記事|別の記事/ });
  await expect(rows.first()).toContainText("別の記事");

  await rows.filter({ hasText: "CRLF記事" }).click();
  await expect(editorOf(page)).toHaveValue("---\ntitle: CRLF記事\n---\n\n本文1行目\n");

  await typeAtEnd(page, "追加の2行目\n");
  const edited = "---\ntitle: CRLF記事\n---\n\n本文1行目\n追加の2行目\n";
  await expect(editorOf(page)).toHaveValue(edited);
  await expect(dirtyMark(page)).toBeVisible();

  await page.getByRole("button", { name: "保存" }).first().click();
  await expect(dirtyMark(page)).toHaveCount(0);

  await page.reload();
  await page.getByRole("button", { name: /CRLF記事/ }).click();
  await expect(editorOf(page)).toHaveValue(edited);

  const disk = await project.readFile("articles/crlf.md");
  expect(disk.equals(Buffer.from(edited.replace(/\n/g, "\r\n"), "utf8"))).toBe(true);

  await expect(page.getByRole("button", { name: /CRLF記事|別の記事/ }).first()).toContainText("CRLF記事");
});
