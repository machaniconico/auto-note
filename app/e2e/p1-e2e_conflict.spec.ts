import { writeFile } from "node:fs/promises";
import { expect, test } from "./fixtures";
import { dirtyMark, editorOf, openArticle, typeAtEnd } from "./p1-helpers";

const ORIGINAL = "---\ntitle: 競合テスト\n---\n\n本文\n";
const EXTERNAL = "---\ntitle: 競合テスト\n---\n\n外部で書き換えた本文\n";
const MINE = ORIGINAL + "自分の編集";

test.beforeEach(async ({ page, project }) => {
  await project.writeFile("articles/c.md", ORIGINAL);
  await openArticle(page, "競合テスト");
  await typeAtEnd(page, "自分の編集");
  await writeFile(project.path("articles/c.md"), EXTERNAL);
  await page.keyboard.press("Control+s");
});

async function revisionTexts(sidecar: { rpc(m: string, p?: Record<string, unknown>): Promise<unknown> }) {
  const list = (await sidecar.rpc("history.list", { path: "articles/c.md" })) as { revisions: { id: string }[] };
  return Promise.all(
    list.revisions.map(async ({ id }) => ((await sidecar.rpc("history.read", { path: "articles/c.md", id })) as { text: string }).text),
  );
}

test("e2e_conflict: overwrite saves my text and keeps the external text in history once", async ({ page, project, sidecar }) => {
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("button", { name: "読み込む" })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "上書き" })).toBeVisible();
  await dialog.getByRole("button", { name: "上書き" }).click();

  await expect(dirtyMark(page)).toHaveCount(0);
  await expect(editorOf(page)).toHaveValue(MINE);
  expect((await project.readFile("articles/c.md")).toString("utf8")).toBe(MINE);
  const texts = await revisionTexts(sidecar);
  expect(texts.filter((text) => text === EXTERNAL)).toHaveLength(1);
});

test("e2e_conflict: reload shows the external text and my text stays restorable from autosave", async ({ page, project, sidecar }) => {
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "読み込む" }).click();

  await expect(editorOf(page)).toHaveValue(EXTERNAL);
  expect((await project.readFile("articles/c.md")).toString("utf8")).toBe(EXTERNAL);
  const saved = (await sidecar.rpc("autosave.read", { path: "articles/c.md" })) as { text: string | null };
  expect(saved.text).toBe(MINE);

  await page.reload();
  await page.getByRole("button", { name: /競合テスト/ }).click();
  const offer = page.getByRole("dialog").filter({ hasText: "復元" });
  await offer.getByRole("button", { name: "はい" }).click();
  await expect(editorOf(page)).toHaveValue(MINE);
});
