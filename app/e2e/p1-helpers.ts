import type { Page } from "@playwright/test";
import { expect } from "./fixtures";

export const dirtyMark = (page: Page) => page.getByText("未保存", { exact: true });
export const editorOf = (page: Page) => page.getByRole("textbox", { name: "エディタ" });

export async function openArticle(page: Page, title: string) {
  await page.goto("/#/articles");
  await page.getByRole("button", { name: new RegExp(title) }).click();
  await expect(editorOf(page)).toBeVisible();
}

/** 実キー入力でエディタ末尾に追記する(ユーザー操作として扱われるよう click + keyboard を使う)。 */
export async function typeAtEnd(page: Page, text: string) {
  await editorOf(page).click();
  await page.keyboard.press("Control+End");
  await page.keyboard.type(text);
}
