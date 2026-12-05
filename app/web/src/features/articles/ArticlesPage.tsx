import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter, type RouterHistory } from "@tanstack/react-router";
import { isTauri } from "@tauri-apps/api/core";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useStore } from "zustand";
import { Button } from "@/components/ui/button";
import { openPath } from "@/lib/opener";
import { cn } from "@/lib/utils";
import { rpc } from "@/rpc/client";
import { toRpcError, type RpcError } from "@/rpc/error";
import { ArticleCheckTools } from "@/features/checks/ArticleCheckTools";
import { Dialog } from "./Dialog";
import { createEditorStore, isDirty } from "./editor-store";
import { ErrorNotice } from "./ErrorNotice";
import { HistoryPanel } from "./HistoryPanel";
import { takeOpenRequest } from "./open-request";
import { Preview } from "./Preview";
import { STATUS_LABELS, type ArticleRef, type ListResult, type PreviewResult, type StatusFilter } from "./types";

const AUTOSAVE_IDLE_MS = 2_000;
const AUTOSAVE_MAX_WAIT_MS = 30_000;
const PREVIEW_DEBOUNCE_MS = 300;

const STATUS_OPTIONS: { value: StatusFilter; label: string }[] = [
  { value: "all", label: "すべて" },
  { value: "draft", label: STATUS_LABELS.draft },
  { value: "ready", label: STATUS_LABELS.ready },
  { value: "scheduled", label: STATUS_LABELS.scheduled },
  { value: "published", label: STATUS_LABELS.published },
];

function formatDate(ms: number): string {
  return new Date(ms).toLocaleDateString("ja-JP", { month: "numeric", day: "numeric" });
}

export function ArticlesPage() {
  const queryClient = useQueryClient();
  const [store] = useState(() => createEditorStore(queryClient));
  const doc = useStore(store, (state) => state.doc);
  const text = useStore(store, (state) => state.text);
  const current = useStore(store, (state) => state.current);
  const dialog = useStore(store, (state) => state.dialog);
  const error = useStore(store, (state) => state.error);
  const unreadable = useStore(store, (state) => state.unreadable);
  const saving = useStore(store, (state) => state.saving);
  const busy = useStore(store, (state) => state.busy);
  const loadFailed = useStore(store, (state) => state.loadFailed);
  const autosaveFailed = useStore(store, (state) => state.autosaveFailed);
  const dirty = useStore(store, isDirty);
  const generation = useStore(store, (state) => state.generation);
  const revision = useStore(store, (state) => state.revision);

  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<StatusFilter>("all");
  const [creating, setCreating] = useState(false);
  const [actionError, setActionError] = useState<RpcError | null>(null);
  const [actionNotice, setActionNotice] = useState("");
  const [reportPending, setReportPending] = useState(false);
  const reportInFlight = useRef(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [preview, setPreview] = useState<(PreviewResult & { path: string }) | null>(null);

  const list = useQuery({
    queryKey: ["articles.list", query, status],
    queryFn: () => rpc<ListResult>("articles.list", { query, status }),
    placeholderData: keepPreviousData,
  });
  const filtered = query !== "" || status !== "all";

  // 自動退避: 入力が 2 秒止まったら、続けて入力していても最初の未退避の入力から 30 秒で書く。
  const timers = useRef<{ generation?: number; idle?: ReturnType<typeof setTimeout>; max?: ReturnType<typeof setTimeout> }>({});
  useEffect(() => {
    const pending = timers.current;
    clearTimeout(pending.idle);
    if (!dirty || pending.generation !== generation) {
      clearTimeout(pending.max);
      pending.max = undefined;
    }
    pending.generation = generation;
    if (!dirty) return;
    const fire = () => {
      clearTimeout(pending.idle);
      clearTimeout(pending.max);
      pending.max = undefined;
      if (store.getState().generation === generation) void store.getState().writeAutosave();
    };
    pending.idle = setTimeout(fire, AUTOSAVE_IDLE_MS);
    pending.max ??= setTimeout(fire, AUTOSAVE_MAX_WAIT_MS);
  }, [revision, dirty, generation, store]);
  useEffect(() => {
    const pending = timers.current;
    return () => {
      clearTimeout(pending.idle);
      clearTimeout(pending.max);
    };
  }, []);

  // 別のルートへの移動は、未保存なら退避してから保存・破棄・キャンセルを確認する。
  const router = useRouter({ warn: false }) as { history: RouterHistory } | null;
  useEffect(() => {
    if (!router) return;
    return router.history.block({
      blockerFn: async () => !(await store.getState().requestLeave()),
      enableBeforeUnload: false,
    });
  }, [router, store]);

  // ウィンドウを閉じる操作も同じ確認を出す。Tauri ではウィンドウの閉じる要求を止めて確認し、離れてよければ破棄する。
  useEffect(() => {
    if (!isTauri()) return;
    const window = getCurrentWindow();
    let disposed = false;
    let closing: Promise<void> | undefined;
    let unlisten: (() => void) | undefined;
    void window
      .onCloseRequested(async (event) => {
        if (!closing && !store.getState().needsLeave()) return;
        event.preventDefault();
        closing ??= store.getState().requestLeave().then(async (allowed) => {
          if (allowed) await window.destroy();
        }).finally(() => { closing = undefined; });
        await closing;
      })
      .then((stop) => {
        if (disposed) stop();
        else unlisten = stop;
      });
    return () => {
      disposed = true;
      unlisten?.();
    };
  }, [store]);

  // Tauri 外(ブラウザ開発時)はページを離れる操作を未保存の間だけ止める。
  useEffect(() => {
    if (!dirty || isTauri()) return;
    const guard = (event: BeforeUnloadEvent) => {
      event.preventDefault();
    };
    window.addEventListener("beforeunload", guard);
    return () => {
      window.removeEventListener("beforeunload", guard);
    };
  }, [dirty]);

  // プレビュー: 記事を開いた直後は即時、編集中は入力から 300 ms 待つ。
  const docPath = doc?.path;
  useEffect(() => {
    if (!docPath) return;
    let stale = false;
    const render = () => {
      rpc<PreviewResult>("preview.render", { path: docPath, text })
        .then((result) => {
          if (!stale) setPreview({ ...result, path: docPath });
        })
        .catch(() => {
          if (!stale) setPreview(null);
        });
    };
    if (!dirty) {
      render();
      return () => {
        stale = true;
      };
    }
    const timer = setTimeout(render, PREVIEW_DEBOUNCE_MS);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [docPath, text, dirty]);

  const editorRef = useRef<HTMLTextAreaElement>(null);
  // チェック画面から「本文を編集」で来たときは、その記事を開く。
  useEffect(() => {
    const requested = takeOpenRequest();
    if (requested) void store.getState().requestSelect(requested);
  }, [store]);
  // 画面全体で Ctrl+S を受け付け、IME 変換中なら確定を待つ。
  useEffect(() => {
    let composing: number | null = null;
    let saveAfterComposition: number | null = null;
    const modalOpen = () => store.getState().dialog !== null
      || document.querySelector('[aria-modal="true"], dialog:modal') !== null;

    const onCompositionStart = () => {
      composing = store.getState().generation;
    };
    const onCompositionEnd = (event: CompositionEvent) => {
      composing = null;
      const pending = saveAfterComposition;
      saveAfterComposition = null;
      const { generation, save } = store.getState();
      if (pending !== generation || modalOpen()) return;
      const editor = editorRef.current;
      void save(event.target === editor ? editor?.value : undefined);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      const imeKey = event.isComposing || event.key === "Process";
      const isS = event.key === "s" || event.key === "S" || (imeKey && event.code === "KeyS");
      if (!(event.ctrlKey || event.metaKey) || !isS) return;
      const { doc, generation, save } = store.getState();
      const blocked = modalOpen();
      if (!doc && !blocked) return;
      event.preventDefault();
      if (event.repeat || blocked) return;
      if (composing === generation || imeKey) saveAfterComposition = generation;
      else void save();
    };

    window.addEventListener("compositionstart", onCompositionStart);
    window.addEventListener("compositionend", onCompositionEnd);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("compositionstart", onCompositionStart);
      window.removeEventListener("compositionend", onCompositionEnd);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [store]);

  const run = (action: () => Promise<void>) => {
    setActionError(null);
    setActionNotice("");
    void (async () => {
      try {
        await action();
      } catch (cause) {
        setActionError(toRpcError(cause));
      }
    })();
  };

  const runReport = (action: () => Promise<void>) => {
    if (reportInFlight.current) return;
    reportInFlight.current = true;
    setReportPending(true);
    run(async () => {
      try {
        await action();
      } finally {
        reportInFlight.current = false;
        setReportPending(false);
      }
    });
  };

  const create = async (title: string) => {
    const created = await rpc<ArticleRef>("articles.create", { title });
    await queryClient.invalidateQueries({ queryKey: ["articles.list"] });
    setCreating(false);
    await store.getState().requestSelect(created.path);
  };

  const visiblePreview = preview && preview.path === doc?.path ? preview : null;

  return (
    <div className="articles">
      <section className="pane list-pane" aria-label="記事一覧">
        <div className="pane-head">
          <h1>記事</h1>
          <Button onClick={() => { setCreating(true); }}>新規作成</Button>
        </div>
        <div className="toolbar">
          <Button variant="ghost" disabled={reportPending} onClick={() => {
            runReport(async () => {
              const { name } = await rpc<{ name: string }>("articles.exportCsv");
              setActionNotice(`記事CSVを出力しました: ${name}`);
            });
          }}>
            CSV出力
          </Button>
          <Button variant="ghost" disabled={reportPending} onClick={() => {
            runReport(async () => {
              const { absPath } = await rpc<{ absPath: string }>("articles.dashboard");
              await openPath(absPath);
              setActionNotice("ダッシュボードを開きました");
            });
          }}>
            ダッシュボード
          </Button>
        </div>
        {actionNotice && <p className="notice" role="status">{actionNotice}</p>}
        <div className="filters">
          <input
            type="text"
            aria-label="検索"
            placeholder="タイトル・タグで検索"
            value={query}
            onChange={(event) => { setQuery(event.target.value); }}
          />
          <select
            aria-label="状態"
            value={status}
            onChange={(event) => { setStatus(event.target.value as StatusFilter); }}
          >
            {STATUS_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>{option.label}</option>
            ))}
          </select>
          <Button
            variant="ghost"
            disabled={!filtered}
            onClick={() => {
              setQuery("");
              setStatus("all");
            }}
          >
            絞り込み解除
          </Button>
        </div>
        {list.isError && <ErrorNotice error={toRpcError(list.error)} onRetry={() => void list.refetch()} />}
        {list.isPending && <p className="pane-empty" role="status">読み込み中…</p>}
        {list.data && list.data.items.length === 0 && (
          <p className="pane-empty">
            {filtered ? "条件に合う記事がありません。絞り込みを解除してください。" : "記事がまだありません。「新規作成」から始めましょう。"}
          </p>
        )}
        {list.data && list.data.items.length > 0 && (
          <ul className="article-list">
            {list.data.items.map((item) => (
              <li key={item.path}>
                <button
                  type="button"
                  className={cn("article-row", item.path === current && "is-current")}
                  aria-current={item.path === current ? "true" : undefined}
                  onClick={() => { void store.getState().requestSelect(item.path, item.error); }}
                >
                  <span className="article-title">{item.title}</span>
                  <span className="article-meta">
                    {item.error ? (
                      <span className="badge badge-danger">読み取り不可</span>
                    ) : (
                      item.status && <span className="badge" data-status={item.status}>{STATUS_LABELS[item.status]}</span>
                    )}
                    <span>{item.name}</span>
                    <time>{formatDate(item.mtimeMs)}</time>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {list.data && <p className="list-count">{list.data.total} / {list.data.totalAll} 件</p>}
      </section>

      <section className="pane editor-pane" aria-label="編集">
        {error && loadFailed ? (
          <div className="load-failed">
            <p>記事を読み込めませんでした。{error.retryable && "「再試行」でもう一度読み込みます。"}</p>
            <ErrorNotice error={error} onRetry={() => { void store.getState().retryLoad(); }} />
          </div>
        ) : (
          error && <ErrorNotice error={error} />
        )}
        {actionError && <ErrorNotice error={actionError} />}
        {unreadable && <div role="alert" className="notice notice-error"><p>{unreadable}</p></div>}
        {doc ? (
          <>
            <div className="pane-head">
              <h2>{doc.name}</h2>
              <span className="save-state" role="status">
                {(dirty || saving) && <span className="dirty-mark">未保存</span>}
                {saving ? " 保存中…" : !dirty && "保存済み"}
              </span>
            </div>
            <div className="toolbar">
              <Button disabled={!dirty || saving || busy !== null} onClick={() => { void store.getState().save(); }}>保存</Button>
              <Button variant="ghost" disabled={busy !== null} onClick={() => { run(() => openPath(doc.absPath)); }}>ファイルを開く</Button>
              <Button
                variant="ghost"
                onClick={() => {
                  run(async () => {
                    const history = await rpc<{ dirAbsPath: string }>("history.list", { path: doc.path, ensureDir: true });
                    await openPath(history.dirAbsPath);
                  });
                }}
              >
                履歴フォルダ
              </Button>
              <Button
                variant="ghost"
                aria-expanded={historyOpen}
                onClick={() => { setHistoryOpen((open) => !open); }}
              >
                履歴
              </Button>
              {autosaveFailed && <span className="toolbar-warn">自動退避に失敗しました</span>}
            </div>
            <ArticleCheckTools store={store} editorRef={editorRef} />
            {doc.parseError && (
              <div role="alert" className="notice notice-warn">
                <p>frontmatter を解釈できません({doc.parseError.message})。本文の編集と保存はできます。</p>
              </div>
            )}
            <textarea
              ref={editorRef}
              className="editor"
              aria-label="エディタ"
              lang="ja"
              spellCheck={false}
              value={text}
              readOnly={busy !== null}
              aria-busy={busy !== null}
              onChange={(event) => { store.getState().setText(event.target.value); }}
            />
            {historyOpen && (
              <HistoryPanel
                path={doc.path}
                text={text}
                onRestore={(id, label) => { store.getState().requestHistoryRestore(id, label); }}
              />
            )}
          </>
        ) : (
          !unreadable && <p className="pane-empty">左の一覧から記事を選ぶか、新規作成してください。</p>
        )}
      </section>

      <Preview preview={visiblePreview} />

      {dialog?.kind === "leave" && (
        <Dialog
          title="未保存の変更があります"
          onCancel={() => { store.getState().dismiss(); }}
          actions={
            <>
              <Button variant="ghost" onClick={() => { store.getState().dismiss(); }}>キャンセル</Button>
              <Button variant="ghost" onClick={() => { store.getState().leaveDiscard(); }}>破棄</Button>
              <Button onClick={() => { void store.getState().leaveSave(); }}>保存</Button>
            </>
          }
        >
          <p>{dialog.switching ? "別の記事を開く前に、編集中の内容を保存しますか。" : "この画面を離れる前に、編集中の内容を保存しますか。"}</p>
          <DiscardNote backup={dialog.revision === revision ? dialog.backup : "pending"} />
        </Dialog>
      )}

      {dialog?.kind === "conflict" && (
        <Dialog
          title="保存できませんでした"
          onCancel={() => { store.getState().dismiss(); }}
          actions={
            <>
              <Button variant="ghost" onClick={() => { store.getState().dismiss(); }}>キャンセル</Button>
              <Button variant="ghost" onClick={() => { void store.getState().conflictReload(); }}>読み込む</Button>
              <Button onClick={() => { void store.getState().conflictOverwrite(); }}>上書き</Button>
            </>
          }
        >
          {dialog.currentHash === null ? (
            <p>ファイルが削除されています。上書きすると、同じ場所に編集中の内容で作り直します。</p>
          ) : (
            <p>編集中に、ファイルが別の場所で書き換えられました。上書きすると外部の内容は保存履歴に残ります。読み込むと、編集中の内容は自動退避に残したうえで外部の内容を表示します。</p>
          )}
        </Dialog>
      )}

      {dialog?.kind === "history" && (
        <Dialog
          title="この版を復元しますか"
          onCancel={() => { store.getState().dismiss(); }}
          actions={
            dirty ? (
              <>
                <Button variant="ghost" onClick={() => { store.getState().dismiss(); }}>キャンセル</Button>
                <Button variant="ghost" onClick={() => { void store.getState().confirmHistoryRestore(false); }}>破棄して復元</Button>
                <Button onClick={() => { void store.getState().confirmHistoryRestore(true); }}>保存して復元</Button>
              </>
            ) : (
              <>
                <Button variant="ghost" onClick={() => { store.getState().dismiss(); }}>キャンセル</Button>
                <Button onClick={() => { void store.getState().confirmHistoryRestore(false); }}>復元</Button>
              </>
            )
          }
        >
          <p>履歴「{dialog.label}」の内容で記事ファイルを置き換えます。復元の直前の内容は「復元前」として履歴に残ります。</p>
          {dirty && <p>編集中の未保存の変更があります。保存してから復元するか、破棄して復元してください。</p>}
        </Dialog>
      )}

      {dialog?.kind === "restore" && (
        <Dialog
          title="退避した内容があります"
          onCancel={() => { store.getState().restoreDecline(); }}
          actions={
            <>
              <Button variant="ghost" onClick={() => { store.getState().restoreDecline(); }}>いいえ</Button>
              <Button onClick={() => { void store.getState().restoreAccept(); }}>はい</Button>
            </>
          }
        >
          <p>前回の編集内容の自動退避が見つかりました。復元しますか。復元しても、保存するまで記事ファイルは変わりません。</p>
        </Dialog>
      )}

      {creating && <CreateDialog onCreate={create} onCancel={() => { setCreating(false); }} />}
    </div>
  );
}

function DiscardNote({ backup }: { backup: "recoverable" | "unavailable" | "failed" | "pending" }) {
  if (backup === "pending") return <p>破棄する前に、最新の変更の自動退避を試みます。</p>;
  if (backup === "recoverable") return <p>破棄しても自動退避は残り、次に開いたときに復元できます。</p>;
  return (
    <p role="alert" className="notice notice-error">
      {backup === "failed" && "自動退避に失敗しました。"}破棄すると編集中の内容は復元できず、失われます。
    </p>
  );
}

function CreateDialog({ onCreate, onCancel }: { onCreate: (title: string) => Promise<void>; onCancel: () => void }) {
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<RpcError | null>(null);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    onCreate(title.trim())
      .catch((cause: unknown) => {
        setError(toRpcError(cause));
      })
      .finally(() => {
        setBusy(false);
      });
  };

  return (
    <Dialog
      title="新しい記事"
      onCancel={onCancel}
      actions={
        <>
          <Button variant="ghost" onClick={onCancel}>キャンセル</Button>
          <Button type="submit" form="create-form" disabled={busy || title.trim() === ""}>作成</Button>
        </>
      }
    >
      <form id="create-form" onSubmit={submit}>
        <input
          type="text"
          aria-label="タイトル"
          placeholder="記事のタイトル"
          value={title}
          onChange={(event) => { setTitle(event.target.value); }}
        />
      </form>
      {error && <ErrorNotice error={error} />}
    </Dialog>
  );
}
