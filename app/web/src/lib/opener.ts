import { isTauri } from "@tauri-apps/api/core";
import { openPath as pluginOpenPath, openUrl } from "@tauri-apps/plugin-opener";

/** 絶対パスのファイル・フォルダを OS の既定アプリで開く。Tauri 外(ブラウザ開発時)では何もしない。 */
export async function openPath(absPath: string): Promise<void> {
  if (isTauri()) await pluginOpenPath(absPath);
}

/** 外部 URL を既定ブラウザで開く。Tauri 外では新しいタブで開く。 */
export async function openExternal(url: string): Promise<void> {
  if (isTauri()) await openUrl(url);
  else window.open(url, "_blank", "noopener,noreferrer");
}
