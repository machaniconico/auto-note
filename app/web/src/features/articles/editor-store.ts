import type { QueryClient } from "@tanstack/react-query";
import { createStore } from "zustand/vanilla";
import { rpc } from "@/rpc/client";
import { toRpcError, type RpcError } from "@/rpc/error";
import type { ArticleGet, ListError, ParseError, SaveResult } from "./types";

export interface OpenDoc {
  path: string;
  name: string;
  absPath: string;
  hash: string;
  loadedText: string;
  parseError: ParseError | null;
}

interface SwitchTarget {
  path: string;
  error: ListError | null;
}

export type Dialog =
  | { kind: "switch"; target: string; targetError: ListError | null; autosaveFailed: boolean }
  | { kind: "leave"; autosaveFailed: boolean }
  | { kind: "conflict"; currentHash: string | null; then: SwitchTarget | null }
  | { kind: "restore" }
  | { kind: "history"; id: string; label: string };

/** 編集を止めて待つ処理。読み込み・保存して移動・読み込み直し・復元の間はエディタを読み取り専用にする。 */
export type Busy = "loading" | "switching" | "reloading" | "restoring";

export interface EditorState {
  /** 選択中の記事(読み取れない記事も含む) */
  current: string | null;
  doc: OpenDoc | null;
  text: string;
  dialog: Dialog | null;
  error: RpcError | null;
  /** 記事を開けない理由(読み取り不可の案内) */
  unreadable: string | null;
  saving: boolean;
  busy: Busy | null;
  autosaveFailed: boolean;
  /** 読み込みに失敗した記事(再試行の対象) */
  loadFailed: SwitchTarget | null;
}

export interface EditorActions {
  setText: (text: string) => void;
  requestSelect: (path: string, listError?: ListError | null) => Promise<void>;
  save: (text?: string) => Promise<void>;
  /** 未保存の編集を自動退避に書く。書けなかったら false。 */
  writeAutosave: () => Promise<boolean>;
  switchSave: () => Promise<void>;
  switchDiscard: () => Promise<void>;
  /** 画面を離れてよいか(ルート移動・ウィンドウを閉じる)。未保存なら退避してから確認を出し、結果を返す。 */
  requestLeave: () => Promise<boolean>;
  leaveSave: () => Promise<void>;
  leaveDiscard: () => void;
  conflictReload: () => Promise<void>;
  conflictOverwrite: () => Promise<void>;
  restoreAccept: () => Promise<void>;
  restoreDecline: () => void;
  requestHistoryRestore: (id: string, label: string) => void;
  confirmHistoryRestore: (saveFirst: boolean) => Promise<void>;
  dismiss: () => void;
  retryLoad: () => Promise<void>;
}

export type EditorStore = ReturnType<typeof createEditorStore>;

/** 「いいえ」を選んだ記事。同じ起動中は復元を再提案しない。 */
const declinedRestore = new Set<string>();

const UNREADABLE_REASONS: Record<string, string> = {
  encoding: "文字コードが UTF-8 ではありません",
  too_large: "ファイルが大きすぎます",
  unsupported_location: "articles フォルダ直下にない記事です",
  yaml: "frontmatter の YAML が壊れています",
  frontmatter: "frontmatter の形式が正しくありません",
  empty_body: "本文が空です",
};

/** 一覧のエラーのうち、本文を取得できず編集できないもの。yaml / frontmatter / empty_body は get して直せる。 */
const UNEDITABLE_LIST_REASONS = new Set<string>(["encoding", "too_large", "unsupported_location"]);

export function unreadableMessage(reason: string | null): string {
  const cause = reason ? UNREADABLE_REASONS[reason] : undefined;
  return `この記事は読み取れません${cause ? `(${cause})` : ""}。ファイルを直接確認してください。`;
}

export function isDirty(state: Pick<EditorState, "doc" | "text">): boolean {
  return state.doc !== null && state.text !== state.doc.loadedText;
}

export function createEditorStore(queryClient: QueryClient) {
  /** 開いている記事の世代。記事を読み込み直すたびに進み、古い世代の応答は捨てる。 */
  let generation = 0;
  /** 実行中の保存と、その後に続ける保存(保存中の Ctrl+S)。 */
  let inflight: Promise<boolean> | null = null;
  let queued: Promise<boolean> | null = null;
  let resolveLeave: ((leave: boolean) => void) | null = null;

  return createStore<EditorState & EditorActions>((set, get) => {
    const refreshList = () => queryClient.invalidateQueries({ queryKey: ["articles.list"] });

    function finishLeave(leave: boolean) {
      const resolve = resolveLeave;
      resolveLeave = null;
      resolve?.(leave);
    }

    async function load(path: string, listError: ListError | null = null) {
      const gen = ++generation;
      inflight = null;
      queued = null;
      set({ current: path, dialog: null, error: null, unreadable: null, loadFailed: null, saving: false, busy: "loading" });
      if (listError && UNEDITABLE_LIST_REASONS.has(listError.reason)) {
        set({ doc: null, text: "", unreadable: unreadableMessage(listError.reason), busy: null });
        return;
      }
      try {
        const article = await rpc<ArticleGet>("articles.get", { path });
        if (gen !== generation) return;
        set({
          doc: {
            path: article.path,
            name: article.name,
            absPath: article.absPath,
            hash: article.hash,
            loadedText: article.text,
            parseError: article.parseError,
          },
          text: article.text,
          busy: null,
          dialog: article.autosave.restorable && !declinedRestore.has(path) ? { kind: "restore" } : null,
        });
      } catch (cause) {
        if (gen !== generation) return;
        const error = toRpcError(cause);
        // 開けなかった記事の上に前の記事のエディタを残さない。同じ行をもう一度押すと再試行する。
        if (error.kind === "article_parse") {
          const reason = error.details?.reason;
          set({ doc: null, text: "", busy: null, unreadable: unreadableMessage(typeof reason === "string" ? reason : null) });
        } else {
          set({ doc: null, text: "", busy: null, error, loadFailed: { path, error: listError } });
        }
      }
    }

    /** 呼んだ時点の本文を保存する。応答が届く前に記事が替わっていたら結果を捨てる。 */
    async function runSave(gen: number, baseHash: string | null | undefined, then: SwitchTarget | null): Promise<boolean> {
      const { doc, text } = get();
      if (!doc || gen !== generation) return false;
      set({ saving: true, error: null });
      try {
        const saved = await rpc<SaveResult>("articles.save", {
          path: doc.path,
          text,
          baseHash: baseHash === undefined ? doc.hash : baseHash,
        });
        void refreshList();
        const latest = get().doc;
        if (gen !== generation || !latest) return false;
        // 保存中に続けた入力は未保存のまま残す(loadedText は送った本文)。
        set({
          saving: false,
          doc: { ...latest, hash: saved.hash, absPath: saved.absPath, loadedText: text, parseError: saved.parseError },
        });
        return true;
      } catch (cause) {
        if (gen !== generation) return false;
        const error = toRpcError(cause);
        if (error.kind === "conflict") {
          const hash = error.details?.currentHash;
          set({
            saving: false,
            dialog: { kind: "conflict", currentHash: typeof hash === "string" ? hash : null, then },
          });
        } else {
          set({ saving: false, error });
        }
        return false;
      }
    }

    /** 保存を 1 本ずつ流す。実行中なら終わったあとに、その時点の本文でもう一度保存する。 */
    function enqueueSave(): Promise<boolean> {
      const gen = generation;
      const start = () => {
        const run = runSave(gen, undefined, null).finally(() => {
          if (inflight === run) inflight = null;
        });
        inflight = run;
        return run;
      };
      if (!inflight) return start();
      queued ??= inflight.then(() => {
        queued = null;
        return start();
      });
      return queued;
    }

    /** 実行中の保存を待ってから、移動などのための保存を 1 回行う。 */
    async function saveBeforeLeaving(gen: number, then: SwitchTarget | null): Promise<boolean> {
      while (inflight ?? queued) await (queued ?? inflight);
      return runSave(gen, undefined, then);
    }

    return {
      current: null,
      doc: null,
      text: "",
      dialog: null,
      error: null,
      unreadable: null,
      saving: false,
      busy: null,
      autosaveFailed: false,
      loadFailed: null,

      setText: (text) => {
        if (get().busy) return;
        set({ text });
      },

      requestSelect: async (path, listError = null) => {
        const state = get();
        if (state.busy && state.busy !== "loading") return;
        if (state.current === path && (state.doc || state.unreadable)) return;
        if (isDirty(state)) {
          const gen = generation;
          set({ busy: "switching" });
          const written = await get().writeAutosave();
          if (gen !== generation) return;
          set({ busy: null, dialog: { kind: "switch", target: path, targetError: listError, autosaveFailed: !written } });
          return;
        }
        await load(path, listError);
      },

      save: async (text) => {
        if (text !== undefined) get().setText(text);
        await enqueueSave();
      },

      writeAutosave: async () => {
        const { doc, text } = get();
        if (!doc || text === doc.loadedText) return true;
        try {
          await rpc("autosave.write", { path: doc.path, text });
          set({ autosaveFailed: false });
          return true;
        } catch {
          set({ autosaveFailed: true });
          return false;
        }
      },

      switchSave: async () => {
        const { dialog } = get();
        if (dialog?.kind !== "switch") return;
        const gen = generation;
        const target = { path: dialog.target, error: dialog.targetError };
        set({ dialog: null, busy: "switching" });
        if (await saveBeforeLeaving(gen, target)) {
          await load(target.path, target.error);
        } else if (gen === generation) {
          set({ busy: null });
        }
      },

      switchDiscard: async () => {
        const { dialog } = get();
        if (dialog?.kind !== "switch") return;
        await load(dialog.target, dialog.targetError);
      },

      requestLeave: async () => {
        if (!isDirty(get())) return true;
        finishLeave(false);
        const gen = generation;
        const written = await get().writeAutosave();
        if (gen !== generation) return false;
        return new Promise<boolean>((resolve) => {
          resolveLeave = resolve;
          set({ dialog: { kind: "leave", autosaveFailed: !written } });
        });
      },

      leaveSave: async () => {
        if (get().dialog?.kind !== "leave") return;
        const gen = generation;
        set({ dialog: null, busy: "switching" });
        const saved = await saveBeforeLeaving(gen, null);
        if (gen === generation) set({ busy: null });
        finishLeave(saved);
      },

      leaveDiscard: () => {
        if (get().dialog?.kind !== "leave") return;
        set({ dialog: null });
        finishLeave(true);
      },

      conflictReload: async () => {
        const { dialog, doc, text } = get();
        if (dialog?.kind !== "conflict" || !doc) return;
        const gen = generation;
        set({ dialog: null, busy: "reloading" });
        try {
          // 退避するのは失敗した保存の本文ではなく、いまエディタにある本文。
          await rpc("autosave.write", { path: doc.path, text });
        } catch (cause) {
          if (gen === generation) set({ busy: null, error: toRpcError(cause) });
          return;
        }
        if (gen === generation) await load(doc.path);
      },

      conflictOverwrite: async () => {
        const { dialog } = get();
        if (dialog?.kind !== "conflict") return;
        const gen = generation;
        set({ dialog: null, busy: dialog.then ? "switching" : null });
        const saved = await runSave(gen, dialog.currentHash, dialog.then);
        if (saved && dialog.then) await load(dialog.then.path, dialog.then.error);
        else if (gen === generation) set({ busy: null });
      },

      restoreAccept: async () => {
        const { doc } = get();
        if (!doc) return;
        const gen = generation;
        set({ dialog: null, busy: "restoring" });
        try {
          const autosave = await rpc<{ text: string | null }>("autosave.read", { path: doc.path });
          if (gen !== generation) return;
          set(autosave.text !== null ? { busy: null, text: autosave.text } : { busy: null });
        } catch (cause) {
          if (gen === generation) set({ busy: null, error: toRpcError(cause) });
        }
      },

      restoreDecline: () => {
        const { doc } = get();
        if (doc) declinedRestore.add(doc.path);
        set({ dialog: null });
      },

      requestHistoryRestore: (id, label) => {
        if (get().doc && !get().busy) set({ dialog: { kind: "history", id, label } });
      },

      confirmHistoryRestore: async (saveFirst) => {
        const { dialog, doc } = get();
        if (dialog?.kind !== "history" || !doc) return;
        const gen = generation;
        set({ dialog: null, busy: "restoring" });
        if (saveFirst && !(await saveBeforeLeaving(gen, null))) {
          if (gen === generation) set({ busy: null });
          return;
        }
        // 破棄した編集の自動退避を、復元直後の再提案ダイアログに出さない(退避ファイルは消さない)。
        declinedRestore.add(doc.path);
        try {
          await rpc("history.restore", { path: doc.path, id: dialog.id });
        } catch (cause) {
          if (gen === generation) set({ busy: null, error: toRpcError(cause) });
          return;
        }
        void queryClient.invalidateQueries({ queryKey: ["history.list"] });
        void refreshList();
        // 復元中に別の記事へ移っていたら、その記事を読み込み直さない。
        if (gen === generation) await load(doc.path);
      },

      retryLoad: async () => {
        const failed = get().loadFailed;
        if (failed && !get().busy) await load(failed.path, failed.error);
      },

      dismiss: () => {
        const leaving = get().dialog?.kind === "leave";
        set({ dialog: null });
        if (leaving) finishLeave(false);
      },
    };
  });
}
