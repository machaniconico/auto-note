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

export type Dialog =
  | { kind: "switch"; target: string; targetError: ListError | null }
  | { kind: "conflict"; text: string; currentHash: string | null; then: string | null }
  | { kind: "restore" }
  | { kind: "history"; id: string; label: string };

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
  autosaveFailed: boolean;
}

export interface EditorActions {
  setText: (text: string) => void;
  requestSelect: (path: string, listError?: ListError | null) => Promise<void>;
  save: (text?: string) => Promise<void>;
  writeAutosave: () => Promise<void>;
  switchSave: () => Promise<void>;
  switchDiscard: () => Promise<void>;
  conflictReload: () => Promise<void>;
  conflictOverwrite: () => Promise<void>;
  restoreAccept: () => Promise<void>;
  restoreDecline: () => void;
  requestHistoryRestore: (id: string, label: string) => void;
  confirmHistoryRestore: (saveFirst: boolean) => Promise<void>;
  dismiss: () => void;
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

export function unreadableMessage(reason: string | null): string {
  const cause = reason ? UNREADABLE_REASONS[reason] : undefined;
  return `この記事は読み取れません${cause ? `(${cause})` : ""}。ファイルを直接確認してください。`;
}

export function isDirty(state: Pick<EditorState, "doc" | "text">): boolean {
  return state.doc !== null && state.text !== state.doc.loadedText;
}

export function createEditorStore(queryClient: QueryClient) {
  let loadSeq = 0;

  return createStore<EditorState & EditorActions>((set, get) => {
    const refreshList = () => queryClient.invalidateQueries({ queryKey: ["articles.list"] });

    async function load(path: string, listError: ListError | null = null) {
      const seq = ++loadSeq;
      set({ current: path, dialog: null, error: null, unreadable: null });
      if (listError) {
        set({ doc: null, text: "", unreadable: unreadableMessage(listError.reason) });
        return;
      }
      try {
        const article = await rpc<ArticleGet>("articles.get", { path });
        if (seq !== loadSeq) return;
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
          dialog: article.autosave.restorable && !declinedRestore.has(path) ? { kind: "restore" } : null,
        });
      } catch (cause) {
        if (seq !== loadSeq) return;
        const error = toRpcError(cause);
        if (error.kind === "article_parse") {
          const reason = error.details?.reason;
          set({ doc: null, text: "", unreadable: unreadableMessage(typeof reason === "string" ? reason : null) });
        } else {
          set({ error });
        }
      }
    }

    async function doSave(text: string, baseHash: string | null | undefined, then: string | null): Promise<boolean> {
      const { doc, saving } = get();
      if (!doc || saving) return false;
      set({ saving: true, error: null });
      try {
        const saved = await rpc<SaveResult>("articles.save", {
          path: doc.path,
          text,
          baseHash: baseHash === undefined ? doc.hash : baseHash,
        });
        set({
          saving: false,
          doc: { ...doc, hash: saved.hash, absPath: saved.absPath, loadedText: text, parseError: saved.parseError },
        });
        void refreshList();
        return true;
      } catch (cause) {
        const error = toRpcError(cause);
        if (error.kind === "conflict") {
          const hash = error.details?.currentHash;
          set({
            saving: false,
            dialog: { kind: "conflict", text, currentHash: typeof hash === "string" ? hash : null, then },
          });
        } else {
          set({ saving: false, error });
        }
        return false;
      }
    }

    return {
      current: null,
      doc: null,
      text: "",
      dialog: null,
      error: null,
      unreadable: null,
      saving: false,
      autosaveFailed: false,

      setText: (text) => {
        set({ text });
      },

      requestSelect: async (path, listError = null) => {
        const state = get();
        if (state.current === path && (state.doc || state.unreadable)) return;
        if (isDirty(state)) {
          await get().writeAutosave();
          set({ dialog: { kind: "switch", target: path, targetError: listError } });
          return;
        }
        await load(path, listError);
      },

      save: async (text) => {
        await doSave(text ?? get().text, undefined, null);
      },

      writeAutosave: async () => {
        const { doc, text } = get();
        if (!doc || text === doc.loadedText) return;
        try {
          await rpc("autosave.write", { path: doc.path, text });
          set({ autosaveFailed: false });
        } catch {
          set({ autosaveFailed: true });
        }
      },

      switchSave: async () => {
        const { dialog } = get();
        if (dialog?.kind !== "switch") return;
        set({ dialog: null });
        if (await doSave(get().text, undefined, dialog.target)) await load(dialog.target, dialog.targetError);
      },

      switchDiscard: async () => {
        const { dialog } = get();
        if (dialog?.kind !== "switch") return;
        await load(dialog.target, dialog.targetError);
      },

      conflictReload: async () => {
        const { dialog, doc } = get();
        if (dialog?.kind !== "conflict" || !doc) return;
        set({ dialog: null });
        try {
          await rpc("autosave.write", { path: doc.path, text: dialog.text });
        } catch (cause) {
          set({ error: toRpcError(cause) });
          return;
        }
        await load(doc.path);
      },

      conflictOverwrite: async () => {
        const { dialog } = get();
        if (dialog?.kind !== "conflict") return;
        set({ dialog: null });
        if (await doSave(dialog.text, dialog.currentHash, dialog.then) && dialog.then) await load(dialog.then);
      },

      restoreAccept: async () => {
        const { doc } = get();
        if (!doc) return;
        set({ dialog: null });
        try {
          const autosave = await rpc<{ text: string | null }>("autosave.read", { path: doc.path });
          if (autosave.text !== null && get().doc?.path === doc.path) set({ text: autosave.text });
        } catch (cause) {
          set({ error: toRpcError(cause) });
        }
      },

      restoreDecline: () => {
        const { doc } = get();
        if (doc) declinedRestore.add(doc.path);
        set({ dialog: null });
      },

      requestHistoryRestore: (id, label) => {
        if (get().doc) set({ dialog: { kind: "history", id, label } });
      },

      confirmHistoryRestore: async (saveFirst) => {
        const { dialog, doc } = get();
        if (dialog?.kind !== "history" || !doc) return;
        set({ dialog: null });
        if (saveFirst && !(await doSave(get().text, undefined, null))) return;
        // 破棄した編集の自動退避を、復元直後の再提案ダイアログに出さない(退避ファイルは消さない)。
        declinedRestore.add(doc.path);
        try {
          await rpc("history.restore", { path: doc.path, id: dialog.id });
        } catch (cause) {
          set({ error: toRpcError(cause) });
          return;
        }
        await load(doc.path);
        void queryClient.invalidateQueries({ queryKey: ["history.list"] });
        void refreshList();
      },

      dismiss: () => {
        set({ dialog: null });
      },
    };
  });
}
