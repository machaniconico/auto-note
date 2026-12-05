import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { rpc } from "@/rpc/client";
import { toRpcError } from "@/rpc/error";
import { ErrorNotice } from "./ErrorNotice";
import { lineDiff } from "./line-diff";
import { REVISION_LABELS, type HistoryList } from "./types";

interface HistoryPanelProps {
  path: string;
  /** エディタの現在の全文(差分の比較先) */
  text: string;
  onRestore: (id: string, label: string) => void;
}

type View = "text" | "diff";

function formatTime(ms: number): string {
  return new Date(ms).toLocaleString("ja-JP", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function formatSize(bytes: number): string {
  return bytes < 1024 ? `${String(bytes)} B` : `${(bytes / 1024).toFixed(1)} KB`;
}

function labelOf(label: string): string {
  return REVISION_LABELS[label] ?? label;
}

export function HistoryPanel({ path, text, onRestore }: HistoryPanelProps) {
  const [selected, setSelected] = useState<{ path: string; id: string } | null>(null);
  const [view, setView] = useState<View>("text");

  const list = useQuery({
    queryKey: ["history.list", path],
    queryFn: () => rpc<HistoryList>("history.list", { path }),
  });
  const revisions = list.data?.revisions ?? [];
  const revision = selected?.path === path ? revisions.find((item) => item.id === selected.id) : undefined;

  const read = useQuery({
    queryKey: ["history.read", path, revision?.id],
    queryFn: () => rpc<{ id: string; text: string }>("history.read", { path, id: revision?.id }),
    enabled: revision !== undefined,
  });

  const diff = view === "diff" && read.data ? lineDiff(read.data.text, text) : null;

  return (
    <section className="history-panel" aria-label="履歴">
      <div className="pane-head">
        <h3>履歴</h3>
        <span className="history-count">{revisions.length} 件</span>
      </div>
      {list.isError && <ErrorNotice error={toRpcError(list.error)} onRetry={() => void list.refetch()} />}
      {list.isPending && <p className="pane-empty" role="status">読み込み中…</p>}
      {list.data && revisions.length === 0 && <p className="pane-empty">この記事の履歴はまだありません。保存すると残ります。</p>}
      {revisions.length > 0 && (
        <ul className="history-list">
          {revisions.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                className={cn("history-row", item.id === revision?.id && "is-current")}
                aria-pressed={item.id === revision?.id}
                onClick={() => { setSelected({ path, id: item.id }); }}
              >
                <span className="badge">{labelOf(item.label)}</span>
                <time>{formatTime(item.createdAtMs)}</time>
                <span className="history-size">{formatSize(item.sizeBytes)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {revision && (
        <div className="history-preview">
          <div className="toolbar">
            <Button variant={view === "text" ? "default" : "ghost"} aria-pressed={view === "text"} onClick={() => { setView("text"); }}>
              全文
            </Button>
            <Button variant={view === "diff" ? "default" : "ghost"} aria-pressed={view === "diff"} onClick={() => { setView("diff"); }}>
              現在との差分
            </Button>
            <Button className="history-restore" disabled={!read.data} onClick={() => { onRestore(revision.id, labelOf(revision.label)); }}>
              この版を復元
            </Button>
          </div>
          {read.isError && <ErrorNotice error={toRpcError(read.error)} onRetry={() => void read.refetch()} />}
          {read.isPending && <p className="pane-empty" role="status">読み込み中…</p>}
          {read.data && view === "text" && <pre className="history-text" aria-label="履歴の内容">{read.data.text}</pre>}
          {read.data && view === "diff" && (
            diff ? (
              <pre className="history-text history-diff" aria-label="現在との差分">
                {diff.map((line, index) => (
                  <span key={index} className={`diff-${line.kind}`}>
                    {line.kind === "add" ? "+ " : line.kind === "del" ? "- " : "  "}
                    {line.text}
                    {"\n"}
                  </span>
                ))}
              </pre>
            ) : (
              <p className="pane-empty">長すぎるため差分を表示できません。全文で確認してください。</p>
            )
          )}
        </div>
      )}
    </section>
  );
}
