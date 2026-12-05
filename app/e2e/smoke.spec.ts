import { expect, test } from "./fixtures";

test("lists an article from the Python sidecar", async ({ page, project }) => {
  await project.writeFile(
    "articles/smoke.md",
    "---\ntitle: Playwright smoke article\n---\n\nThis article lives in the temporary project.\n",
  );

  await page.goto("/#/articles");

  await expect(page.getByRole("button", { name: /Playwright smoke article/ })).toBeVisible();
});
