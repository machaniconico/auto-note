import { expect, test } from "./fixtures";
import { dirtyMark, editorOf, openArticle, typeAtEnd } from "./p1-helpers";

const A = "---\ntitle: 記事A\n---\n\n本文A\n";
const B = "---\ntitle: 記事B\n---\n\n本文B\n";

test.beforeEach(async ({ page, project }) => {
  await project.writeFile("articles/a.md", A);
  await project.writeFile("articles/b.md", B);
  await openArticle(page, "記事A");
  await typeAtEnd(page, "編集");
});

async function expectNothingLost(page: import("@playwright/test").Page, project: { readFile(n: string): Promise<Buffer> }) {
  await expect(editorOf(page)).toHaveValue(A + "編集");
  await expect(dirtyMark(page)).toBeVisible();
  expect((await project.readFile("articles/a.md")).toString("utf8")).toBe(A);
}

test("e2e_unsaved_guard: switching to another article asks and cancel keeps the edit", async ({ page, project }) => {
  await page.getByRole("button", { name: /記事B/ }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("button", { name: "保存" })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "破棄" })).toBeVisible();
  await dialog.getByRole("button", { name: "キャンセル" }).click();
  await expect(dialog).toHaveCount(0);
  await expectNothingLost(page, project);
});

test("e2e_unsaved_guard: navigating to another route asks and cancel keeps the edit", async ({ page, project }) => {
  await page.getByRole("link", { name: "設定" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("button", { name: "キャンセル" })).toBeVisible();
  await dialog.getByRole("button", { name: "キャンセル" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page).toHaveURL(/#\/articles/);
  await expectNothingLost(page, project);
});

test("e2e_unsaved_guard: closing the window asks and cancel keeps the page open", async ({ page, project }) => {
  const shown = page.waitForEvent("dialog");
  await page.close({ runBeforeUnload: true });
  const dialog = await shown;
  expect(dialog.type()).toBe("beforeunload");
  await dialog.dismiss();
  expect(page.isClosed()).toBe(false);
  await expectNothingLost(page, project);
});
