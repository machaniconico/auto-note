import { readdir } from "node:fs/promises";
import { expect, test } from "./fixtures";
import { dirtyMark, editorOf, openArticle, typeAtEnd } from "./p1-helpers";

test("e2e_kill_and_restore", async ({ page, project, sidecar, relaunchApp }) => {
  const original = "---\ntitle: 復元テスト\n---\n\n本文\n";
  await project.writeFile("articles/r.md", original);
  // アプリが落ちた想定なので、再読込時の離脱確認は受け入れる。
  page.on("dialog", (dialog) => void dialog.accept());

  await openArticle(page, "復元テスト");
  await typeAtEnd(page, "未保存の編集");
  await page.waitForTimeout(3000);
  await sidecar.kill();
  await relaunchApp();

  await page.getByRole("button", { name: /復元テスト/ }).click();
  const offer = page.getByRole("dialog").filter({ hasText: "復元" });
  await expect(offer).toBeVisible();
  await offer.getByRole("button", { name: "はい" }).click();

  const edited = original + "未保存の編集";
  await expect(editorOf(page)).toHaveValue(edited);
  await expect(dirtyMark(page)).toBeVisible();
  expect((await project.readFile("articles/r.md")).toString("utf8")).toBe(original);

  await editorOf(page).focus();
  await page.keyboard.press("Control+s");
  await expect(dirtyMark(page)).toHaveCount(0);
  const diskNow = async () => (await project.readFile("articles/r.md")).toString("utf8");
  await expect.poll(diskNow, { timeout: 5000 }).toBe(edited);
  const left = await readdir(project.path(".auto-note/autosaves")).catch(() => [] as string[]);
  expect(left.filter((name) => name.endsWith(".autosave"))).toEqual([]);
});
