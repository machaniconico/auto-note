import { expect, test } from "./fixtures";
import { dirtyMark, openArticle, typeAtEnd } from "./p1-helpers";

test("e2e_ctrl_s", async ({ page, project }) => {
  const original = "---\ntitle: 保存テスト\n---\n\n本文\n";
  await project.writeFile("articles/s.md", original);

  await openArticle(page, "保存テスト");
  await typeAtEnd(page, "追記");
  await expect(dirtyMark(page)).toBeVisible();

  await page.keyboard.press("Control+s");

  await expect(dirtyMark(page)).toHaveCount(0);
  expect((await project.readFile("articles/s.md")).toString("utf8")).toBe(original + "追記");
  await expect(page.getByRole("status").filter({ hasText: "保存" })).toBeVisible();
  await expect
    .poll(async () => (await project.readFile("articles/s.md")).toString("utf8"), { timeout: 5000 })
    .toBe(original + "追記");
});
