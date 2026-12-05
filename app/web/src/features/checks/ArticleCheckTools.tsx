import { useRef, useState, type RefObject } from "react";
import { useStore } from "zustand";
import { Button } from "@/components/ui/button";
import { ErrorNotice } from "@/features/articles/ErrorNotice";
import { isDirty, ownerOf, sameOwner, type ArticleOwner, type EditorStore } from "@/features/articles/editor-store";
import { rpc } from "@/rpc/client";
import { toRpcError, type RpcError } from "@/rpc/error";
import { useConfirm } from "./ConfirmDialog";
import { IMAGE_OPTIMIZE_DEFAULT, ImageDialog, type ImageValues } from "./ImageDialog";
import { MetaDialog, type MetaValues } from "./MetaDialog";
import { dispatchNextAction } from "./next-action";
import { ReportView } from "./ReportView";
import type { NextAction, Report } from "./types";

export const DIRTY_RELOAD_GUIDANCE =
  "編集中の未保存の内容があるため、記事を読み込み直していません。保存すると外部の変更と衝突します。保存時の確認で「読み込む」を選ぶか、内容を保存・破棄してから開き直してください。";
export const SAVE_FIRST_GUIDANCE = "未保存の編集があります。先に保存してからメタ編集を開いてください。";
const SWITCHED_GUIDANCE = "記事が切り替わったため、結果を反映しませんでした。";
const CONFLICT_GUIDANCE =
  "記事ファイルが別の場所で書き換えられたため、書き込みませんでした。「読み込む」で最新の内容を読み込み直してから、もう一度操作してください。";

interface Preview {
  title: string | null;
  summary: string | null;
  tags: string[] | null;
  cover: string | null;
}

/** 記事ごとの画面の状態。`owner` の記事・世代でなくなったら表示しない。 */
interface View {
  owner: ArticleOwner;
  report: Report | null;
  notice: string;
  error: RpcError | null;
  conflict: boolean;
  pending: boolean;
  meta: { values: MetaValues; baseHash: string } | null;
  image: { cursor: number | null } | null;
}

const emptyView = (owner: ArticleOwner): View => ({
  owner, report: null, notice: "", error: null, conflict: false, pending: false, meta: null, image: null,
});

/** 記事画面のチェック系の操作。記事に結びついた書き込みとエディタへの反映は store のキューを通す。 */
export function ArticleCheckTools({ store, editorRef }: { store: EditorStore; editorRef: RefObject<HTMLTextAreaElement | null> }) {
  const doc = useStore(store, (state) => state.doc);
  const current = useStore(store, (state) => state.current);
  const generation = useStore(store, (state) => state.generation);
  const busyEditor = useStore(store, (state) => state.busy);
  const unsaved = useStore(store, (state) => isDirty(state) || state.saving);
  const [stored, setView] = useState<View>(() => emptyView(ownerOf(store.getState())));
  const inFlight = useRef<{ owner: ArticleOwner } | null>(null);
  const inserting = useRef(false);
  const [confirm, confirmDialog] = useConfirm(JSON.stringify([current, generation]));

  if (!doc) return null;
  const owner: ArticleOwner = { articleIdentity: current, generation };
  const view = sameOwner(stored.owner, owner) ? stored : emptyView(owner);

  /** 持ち主が今も同じ表示のときだけ書き換える。遅れて届いた別の記事の結果は捨てる。 */
  const update = (from: ArticleOwner, patch: Partial<View>) => {
    setView((prev) => (sameOwner(prev.owner, from) ? { ...prev, ...patch } : prev));
  };
  /** 操作の中で自分で記事を読み直したら、表示を新しい世代に付け替える。 */
  const rebind = (from: ArticleOwner, next: ArticleOwner) => {
    setView((prev) => (sameOwner(prev.owner, from) ? { ...prev, owner: next } : prev));
    return next;
  };
  const begin = (patch: Partial<View>) => {
    const from = ownerOf(store.getState());
    setView((prev) => ({ ...(sameOwner(prev.owner, from) ? prev : emptyView(from)), ...patch }));
    return from;
  };
  const isCurrent = (from: ArticleOwner) => sameOwner(ownerOf(store.getState()), from);

  /** 操作は、読み直して世代が進んだらその世代を返す。 */
  const act = (action: (from: ArticleOwner) => Promise<ArticleOwner | undefined>) => {
    const running = inFlight.current;
    if (running && isCurrent(running.owner)) return;
    const token = { owner: begin({ pending: true, error: null, notice: "", conflict: false }) };
    inFlight.current = token;
    void (async () => {
      let last = token.owner;
      try {
        last = (await action(token.owner)) ?? last;
      } catch (cause) {
        const failure = toRpcError(cause);
        update(last, failure.kind === "conflict" ? { conflict: true } : { error: failure });
      } finally {
        if (inFlight.current === token) {
          inFlight.current = null;
          update(last, { pending: false });
        }
      }
    })();
  };

  const showReport = async (from: ArticleOwner, method: string, params: Record<string, unknown>) => {
    const report = await rpc<Report>(method, params);
    update(from, { report });
    return undefined;
  };

  const mark = async (from: ArticleOwner) => {
    const done = await store.getState().runForArticle(from, async (start) => {
      const report = await rpc<Report>("publishReady.mark", { path: start.doc.path, baseHash: start.doc.hash });
      return { report, reloaded: await start.reloadIfClean() };
    });
    if (!done) return undefined;
    const next = rebind(from, done.owner);
    update(next, { report: done.value.report, notice: done.value.reloaded ? "" : DIRTY_RELOAD_GUIDANCE });
    return next;
  };

  /** 初期値と baseHash は、キューの中で同じ保存済みの版から取る。未保存の編集があれば開かない。 */
  const openMeta = async (from: ArticleOwner) => {
    const done = await store.getState().runForArticle(from, async (start) => {
      if (start.dirty) return null;
      const preview = await rpc<Preview>("preview.render", { path: start.doc.path, text: start.baseline });
      const values: MetaValues = {
        title: preview.title ?? "",
        summary: preview.summary ?? "",
        tags: (preview.tags ?? []).join(", "),
        cover: preview.cover ?? "",
      };
      return { values, baseHash: start.doc.hash };
    });
    if (done) update(from, done.value ? { meta: done.value } : { notice: SAVE_FIRST_GUIDANCE });
    return undefined;
  };

  const saveMeta = (from: ArticleOwner, baseHash: string) => async (values: MetaValues) => {
    try {
      const done = await store.getState().runForArticle(from, async (start) => {
        if (start.dirty) return "unsaved" as const;
        await rpc("articles.updateMeta", { path: start.doc.path, baseHash, ...values });
        return (await start.reloadIfClean()) ? "reloaded" as const : "written" as const;
      });
      if (!done) {
        update(from, { meta: null, notice: SWITCHED_GUIDANCE });
        return;
      }
      const notices = { unsaved: SAVE_FIRST_GUIDANCE, reloaded: "", written: DIRTY_RELOAD_GUIDANCE };
      update(rebind(from, done.owner), { meta: null, notice: notices[done.value] });
    } catch (cause) {
      const failure = toRpcError(cause);
      if (failure.kind !== "conflict") throw failure;
      update(from, { meta: null, conflict: true });
    }
  };

  const insertImage = (from: ArticleOwner, cursor: number | null) => async (values: ImageValues) => {
    if (inserting.current) return;
    inserting.current = true;
    try {
      const done = await store.getState().runForArticle(from, async (start) => {
        const result = await rpc<{ markdown: string; relativePath: string }>("images.insert", {
          path: start.doc.path,
          sourceAbsPath: values.sourceAbsPath,
          altText: values.altText,
          optimize: values.optimize,
        });
        const { text, setText } = store.getState();
        const at = Math.min(cursor ?? text.length, text.length);
        setText(text.slice(0, at) + result.markdown + text.slice(at));
        return { result, end: at + result.markdown.length };
      });
      if (!done) {
        update(from, { image: null, notice: "記事が切り替わったため、画像を挿入しませんでした。" });
        return;
      }
      update(from, { image: null, notice: `画像を挿入しました: ${done.value.result.relativePath}` });
      const editor = editorRef.current;
      const { end } = done.value;
      requestAnimationFrame(() => {
        editor?.focus();
        editor?.setSelectionRange(end, end);
      });
    } finally {
      inserting.current = false;
    }
  };

  const runNext = async (from: ArticleOwner) => {
    const path = doc.path;
    const { action } = await rpc<{ action: NextAction }>("publishReady.runNext", { path, articleFocus: true });
    if (!isCurrent(from)) return undefined;
    let last = from;
    await dispatchNextAction(action, {
      report: async (method, params) => { await showReport(from, method, params); },
      editMeta: async () => { await openMeta(from); },
      mark: async () => { last = (await mark(from)) ?? last; },
      notice: (notice) => { update(from, { notice }); },
      path,
      show: (report) => { update(from, { report }); },
      confirm,
      isCurrent: () => isCurrent(from),
    });
    return last;
  };

  const disabled = view.pending || busyEditor !== null;
  const button = (label: string, action: (from: ArticleOwner) => Promise<ArticleOwner | undefined>) => (
    <Button variant="ghost" disabled={disabled} onClick={() => { act(action); }}>{label}</Button>
  );
  const report = (method: string) => (from: ArticleOwner) => showReport(from, method, { path: doc.path });

  return (
    <>
      <div className="toolbar" role="group" aria-label="チェック">
        {button("選択記事チェック", report("check.article"))}
        {button("改善プラン", report("review.improvementPlan"))}
        {button("画像チェック", report("images.check"))}
        <Button
          variant="ghost"
          disabled={disabled}
          onClick={() => { begin({ image: { cursor: editorRef.current?.selectionStart ?? null } }); }}
        >
          画像挿入
        </Button>
        {button("メタ編集", openMeta)}
        {button("投稿準備", report("publishReady.check"))}
        {button("HTML確認", report("publishReady.generateHelper"))}
        {button("次を確認", runNext)}
        {button("公開準備OKにする", mark)}
      </div>
      {view.notice && <p className="notice notice-info" role="status">{view.notice}</p>}
      {view.conflict && (
        <div role="alert" className="notice notice-warn">
          <p>{CONFLICT_GUIDANCE}</p>
          <Button
            variant="ghost"
            onClick={() => {
              update(owner, { conflict: false });
              void store.getState().reloadCurrent();
            }}
          >
            読み込む
          </Button>
        </div>
      )}
      {view.error && <ErrorNotice error={view.error} />}
      {view.report && <ReportView report={view.report} />}
      {view.meta && (
        <MetaDialog
          initial={view.meta.values}
          unsaved={unsaved}
          onSubmit={saveMeta(owner, view.meta.baseHash)}
          onCancel={() => { update(owner, { meta: null }); }}
        />
      )}
      {view.image && (
        <ImageDialog
          optimizeDefault={IMAGE_OPTIMIZE_DEFAULT}
          onSubmit={insertImage(owner, view.image.cursor)}
          onCancel={() => { update(owner, { image: null }); }}
        />
      )}
      {confirmDialog}
    </>
  );
}
