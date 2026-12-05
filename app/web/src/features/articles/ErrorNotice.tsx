import { Button } from "@/components/ui/button";
import type { RpcError, RpcErrorKind } from "@/rpc/error";

const TITLES: Record<RpcErrorKind, string> = {
  parse: "入力を解釈できませんでした",
  validation: "入力内容を確認してください",
  not_found: "見つかりませんでした",
  conflict: "ファイルが外部で変更されています",
  article_parse: "記事を読み取れませんでした",
  io: "ファイルの操作に失敗しました",
  browser_login_required: "ブラウザでのログインが必要です",
  browser_selector: "ブラウザの画面構成が変わっています",
  browser_timeout: "ブラウザの応答がありませんでした",
  cancelled: "処理を中止しました",
  sidecar_restarted: "内部プロセスが再起動しました。もう一度お試しください",
  internal: "内部エラーが発生しました",
};

export function ErrorNotice({ error, onRetry }: { error: RpcError; onRetry?: () => void }) {
  return (
    <div role="alert" className="notice notice-error">
      <strong>{TITLES[error.kind]}</strong>
      <p>{error.message}</p>
      {error.hint && <p className="notice-hint">{error.hint}</p>}
      <div className="notice-foot">
        <small>ID {error.traceId.slice(0, 8)}</small>
        {onRetry && (error.retryable || error.kind === "sidecar_restarted" || error.kind === "io") && (
          <Button variant="ghost" onClick={onRetry}>再試行</Button>
        )}
      </div>
    </div>
  );
}
