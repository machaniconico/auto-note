import { invoke, isTauri } from "@tauri-apps/api/core";
import { openUrl } from "@tauri-apps/plugin-opener";
import type { Hello } from "@/rpc/client";
import { rpc } from "@/rpc/client";
import { toRpcError } from "@/rpc/error";

/** サイドカーの絶対パスをプロジェクトフォルダ基準の相対パス(`/` 区切り)にする。外なら null。 */
export function toProjectRelative(projectDir: string, absPath: string): string | null {
  const root = projectDir.replace(/\\/g, "/").replace(/\/+$/, "");
  const target = absPath.replace(/\\/g, "/");
  if (!target.startsWith(`${root}/`)) return null;
  return target.slice(root.length + 1);
}

/**
 * 絶対パスのファイル・フォルダを OS の既定アプリで開く。Tauri 外(ブラウザ開発時)では何もしない。
 * 開ける場所の判定は Rust の `open_project_path` が実体パスで行う(articles 直下の .md と履歴フォルダだけ)。
 */
export async function openPath(absPath: string): Promise<void> {
  if (!isTauri()) return;
  const { projectDir } = await rpc<Hello>("system.status");
  const rel = toProjectRelative(projectDir, absPath);
  if (rel === null) {
    throw toRpcError({ kind: "validation", message: "プロジェクトフォルダの外は開けません", retryable: false });
  }
  await invoke("open_project_path", { rel });
}

/** 外部 URL を既定ブラウザで開く。http(s) 以外は開かない。Tauri 外では新しいタブで開く。 */
export async function openExternal(url: string): Promise<void> {
  if (!/^https?:\/\//i.test(url)) return;
  if (isTauri()) await openUrl(url);
  else window.open(url, "_blank", "noopener,noreferrer");
}
