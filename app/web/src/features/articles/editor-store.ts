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
  parseError: ParseError | null;
}

interface SwitchTarget {
  path: string;
  error: ListError | null;
}

export type Dialog =
  | { kind: "leave"; switching: boolean; backup: Backup; revision: number }
  | { kind: "conflict"; currentHash: string | null }
  | { kind: "restore" }
  | { kind: "history"; id: string; label: string };

/** 編集を止めて待つ処理。読み込み・保存して移動・読み込み直し・復元の間はエディタを読み取り専用にする。 */
export type Busy = "loading" | "switching" | "reloading" | "restoring";

export interface EditorState {
  /** 選択中の記事(読み取れない記事も含む) */
  current: string | null;
  doc: OpenDoc | null;
  text: string;
  baseline: string;
  generation: number;
  revision: number;
  dialog: Dialog | null;
  error: RpcError | null;
  /** 記事を開けない理由(読み取り不可の案内) */
  unreadable: string | null;
  saving: boolean;
  textBeingSaved: string | null;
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
  /** 画面を離れてよいか(ルート移動・ウィンドウを閉じる)。未保存なら退避してから確認を出し、結果を返す。 */
  requestLeave: () => Promise<boolean>;
  leaveSave: () => Promise<void>;
  leaveDiscard: () => void;
  needsLeave: () => boolean;
  conflictReload: () => Promise<void>;
  conflictOverwrite: () => Promise<void>;
  restoreAccept: () => Promise<void>;
  restoreDecline: () => void;
  requestHistoryRestore: (id: string, label: string) => void;
  confirmHistoryRestore: (saveFirst: boolean) => Promise<void>;
  dismiss: () => void;
  retryLoad: () => Promise<void>;
  /** 外から記事ファイルを書き換えた後の読み直し。未保存の編集があれば何もせず false を返す。 */
  reloadAfterWrite: (path: string) => Promise<boolean>;
  /** 編集中の内容を自動退避に残したうえで、ディスクの内容を読み直す。 */
  reloadCurrent: () => Promise<void>;
  /**
   * 記事に結びついた操作を直列キューで走らせる。走る時点で `owner` の記事・世代でなければ走らせず null を返す。
   * 結果には操作を終えた時点の記事・世代を添える(操作の中で読み直すと世代が進む)。
   */
  runForArticle: <T>(owner: ArticleOwner, command: (start: ArticleStart) => Promise<T> | T) => Promise<{ value: T; owner: ArticleOwner } | null>;
}

/** 記事に結びついた結果の持ち主。記事の切り替えや読み直しで世代が進む。 */
export interface ArticleOwner {
  articleIdentity: string | null;
  generation: number;
}

/** `runForArticle` の操作が走り始めた時点の記事。キューの中なので保存は走っていない。 */
export interface ArticleStart {
  doc: OpenDoc;
  /** 保存済みの本文(`doc.hash` と同じ版) */
  baseline: string;
  dirty: boolean;
  /** 未保存の編集がなければ記事を読み直して true。あれば何もせず false。 */
  reloadIfClean: () => Promise<boolean>;
}

export const ownerOf = (state: Pick<EditorState, "current" | "generation">): ArticleOwner =>
  ({ articleIdentity: state.current, generation: state.generation });

export const sameOwner = (a: ArticleOwner, b: ArticleOwner) =>
  a.articleIdentity === b.articleIdentity && a.generation === b.generation;

export type EditorStore = ReturnType<typeof createEditorStore>;

/** 復元提案を抑止する記事。新しい復元可能な自動保存ができたら解除する。 */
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

export function isDirty(state: Pick<EditorState, "doc" | "text" | "baseline" | "saving" | "textBeingSaved">): boolean {
  return state.doc !== null && (
    state.text !== state.baseline || (state.saving && state.text !== state.textBeingSaved)
  );
}

type Backup = "recoverable" | "unavailable" | "failed";
type Decision = "save" | "discard" | "cancel" | "reload" | "overwrite";
type Conflict = Extract<Dialog, { kind: "conflict" }>;
type SaveOutcome = "saved" | "failed" | Conflict;

interface Identity {
  articleIdentity: string | null;
  generation: number;
}

interface Snapshot extends Identity {
  doc: OpenDoc | null;
  textSnapshot: string;
  revision: number;
  dirty: boolean;
}

interface LeaveRequest {
  target: SwitchTarget | null;
  external: boolean;
  decision: Decision | null;
  result: Promise<boolean>;
}

interface SaveRequest {
  owner: Identity;
  leave: LeaveRequest | null;
  text: string | null;
  done: Promise<void>;
}

export function createEditorStore(queryClient: QueryClient) {
  return createStore<EditorState & EditorActions>((set, get) => {
    let tail = Promise.resolve();
    let pending = 0;
    let leave: LeaveRequest | null = null;
    let answer: ((decision: Decision) => void) | null = null;
    // 待っているか実行中の保存。同じ記事・同じ本文への保存要求はこれに合流させ、書き込みを重ねない。
    let saveRequest: SaveRequest | null = null;

    const refreshList = () => queryClient.invalidateQueries({ queryKey: ["articles.list"] });
    const identity = (): Identity => ({ articleIdentity: get().current, generation: get().generation });
    const snapshot = (): Snapshot => {
      const state = get();
      return { ...identity(), doc: state.doc, textSnapshot: state.text, revision: state.revision, dirty: isDirty(state) };
    };
    const matches = (owner: Identity) =>
      owner.articleIdentity === get().current && owner.generation === get().generation;

    // Commands capture their text when they run. Article-bound commands also carry the
    // identity from enqueue time, so an old shortcut cannot act on a newly opened article.
    function enqueue<T>(command: (start: Snapshot) => Promise<T> | T): Promise<T> {
      pending += 1;
      const result = tail.then(() => command(snapshot())).finally(() => { pending -= 1; });
      tail = result.then(() => undefined, () => undefined);
      return result;
    }

    async function load({ path, error: listError }: SwitchTarget) {
      set({
        current: path, generation: get().generation + 1, dialog: null, error: null,
        unreadable: null, loadFailed: null, busy: "loading", autosaveFailed: false,
      });
      const start = snapshot();
      if (listError && UNEDITABLE_LIST_REASONS.has(listError.reason)) {
        set({ doc: null, text: "", baseline: "", unreadable: unreadableMessage(listError.reason), busy: null });
        return;
      }
      try {
        const article = await rpc<ArticleGet>("articles.get", { path });
        if (!matches(start)) return;
        set({
          doc: {
            path: article.path, name: article.name, absPath: article.absPath,
            hash: article.hash, parseError: article.parseError,
          },
          text: article.text,
          baseline: article.text,
          busy: null,
          dialog: article.autosave.restorable && !declinedRestore.has(path) ? { kind: "restore" } : null,
        });
      } catch (cause) {
        if (!matches(start)) return;
        const error = toRpcError(cause);
        const reason = error.details?.reason;
        set({ doc: null, text: "", baseline: "", busy: null });
        if (error.kind === "article_parse" || (error.kind === "validation" && reason === "too_large")) {
          set({ unreadable: unreadableMessage(typeof reason === "string" ? reason : null) });
        } else {
          set({ error, loadFailed: { path, error: listError } });
        }
      }
    }

    async function save(start: Snapshot, overwrite?: Conflict): Promise<SaveOutcome> {
      const { doc, textSnapshot } = start;
      if (!doc) return "failed";
      set({ saving: true, textBeingSaved: textSnapshot, error: null });
      try {
        const saved = await rpc<SaveResult>("articles.save", {
          path: doc.path, text: textSnapshot, baseHash: overwrite ? overwrite.currentHash : doc.hash,
        });
        if (!matches(start)) return "failed";
        set({
          doc: { ...doc, hash: saved.hash, absPath: saved.absPath, parseError: saved.parseError },
          baseline: textSnapshot,
          autosaveFailed: false,
        });
        void refreshList();
        return "saved";
      } catch (cause) {
        if (!matches(start)) return "failed";
        const error = toRpcError(cause);
        if (error.kind === "conflict") {
          const hash = error.details?.currentHash;
          return { kind: "conflict", currentHash: typeof hash === "string" ? hash : null };
        }
        set({ error });
        return "failed";
      } finally {
        if (matches(start)) set({ saving: false, textBeingSaved: null });
      }
    }

    async function saveAndReport(start: Snapshot, overwrite?: Conflict): Promise<boolean> {
      const result = await save(start, overwrite);
      if (!matches(start)) return false;
      if (typeof result === "object") set({ dialog: result });
      return result === "saved";
    }

    async function backup(start: Snapshot, reportError = false): Promise<Backup> {
      if (!start.doc) return "unavailable";
      try {
        const result = await rpc<{ written: boolean; sizeBytes: number }>("autosave.write", {
          path: start.doc.path, text: start.textSnapshot,
        });
        if (!matches(start)) return "unavailable";
        const recoverable = result.written && result.sizeBytes > 0;
        if (recoverable) declinedRestore.delete(start.doc.path);
        set({ autosaveFailed: false });
        return recoverable ? "recoverable" : "unavailable";
      } catch (cause) {
        if (!matches(start)) return "unavailable";
        set({ autosaveFailed: true, ...(reportError ? { error: toRpcError(cause) } : {}) });
        return "failed";
      }
    }

    async function reload(start: Snapshot) {
      if (!start.doc) return;
      set({ busy: "reloading", error: null });
      if (await backup(start, true) !== "failed" && matches(start)) {
        await load({ path: start.doc.path, error: null });
      } else if (matches(start)) {
        set({ busy: null });
      }
    }

    // Dialog buttons supply input to the running leave command. All callers share
    // its result, including requests that arrive while a backup or save is pending.
    function ask(dialog: Dialog): Promise<Decision> {
      return new Promise((resolve) => {
        answer = resolve;
        set({ dialog, busy: null });
      });
    }

    function decide(decision: Decision) {
      const resolve = answer;
      if (!resolve) return;
      answer = null;
      if (decision === "cancel") leave = null;
      set({ dialog: null, busy: "switching" });
      resolve(decision);
    }

    async function saveForLeave(start: Snapshot): Promise<boolean> {
      let result = await save(start);
      while (matches(start) && typeof result === "object") {
        const decision = await ask(result);
        if (!matches(start)) return false;
        if (decision === "reload") await reload(snapshot());
        if (decision !== "overwrite") return false;
        result = await save(snapshot(), result);
      }
      return matches(start) && result === "saved";
    }

    async function runLeave(request: LeaveRequest, start: Snapshot): Promise<boolean> {
      if (start.dirty) {
        set({ dialog: null });
        let draft = start;
        let status = await backup(draft);
        while (matches(start)) {
          const decision = await ask({
            kind: "leave", switching: request.target !== null, backup: status, revision: draft.revision,
          });
          request.decision ??= decision;
          if (decision === "cancel" || !matches(start)) return false;
          const latest = snapshot();
          if (decision === "save") {
            if (!(await saveForLeave(latest))) return false;
            break;
          }
          if (latest.revision !== draft.revision) {
            draft = latest;
            status = await backup(draft);
            // The earlier confirmation did not cover a draft that cannot be recovered.
            if (status !== "recoverable") continue;
          }
          break;
        }
      }
      if (!matches(start)) return false;
      if (request.target) await load(request.target);
      else if (request.external) {
        // Retire queued writes for the editor the router or window is about to remove.
        set({ generation: get().generation + 1 });
      }
      return true;
    }

    function requestLeave(target: SwitchTarget | null): Promise<boolean> {
      if (leave) {
        if (target) leave.target ??= target;
        else leave.external = true;
        return leave.result;
      }
      const request: LeaveRequest = {
        target,
        external: target === null,
        decision: null,
        result: enqueue(async (start) => {
          try {
            return await runLeave(request, start);
          } finally {
            if (leave === request) leave = null;
            answer = null;
            if (get().busy === "switching") set({ busy: null });
          }
        }),
      };
      leave = request;
      return request.result;
    }

    function forDialog<K extends Dialog["kind"]>(
      kind: K,
      command: (start: Snapshot, dialog: Extract<Dialog, { kind: K }>) => Promise<void> | void,
    ): Promise<void> {
      const owner = identity();
      const expected = get().dialog;
      return enqueue(async (start) => {
        const dialog = get().dialog;
        if (!matches(owner) || (expected && dialog !== expected) || dialog?.kind !== kind) return;
        set({ dialog: null });
        await command(start, dialog as Extract<Dialog, { kind: K }>);
      });
    }

    return {
      current: null,
      doc: null,
      text: "",
      baseline: "",
      generation: 0,
      revision: 0,
      dialog: null,
      error: null,
      unreadable: null,
      saving: false,
      textBeingSaved: null,
      busy: null,
      autosaveFailed: false,
      loadFailed: null,

      setText: (text) => {
        const state = get();
        if (state.doc && !state.busy && text !== state.text) set({ text, revision: state.revision + 1 });
      },

      requestSelect: async (path, listError = null) => {
        const { current, doc, unreadable, busy } = get();
        if (busy === "restoring" || busy === "reloading") return;
        if (current === path && (doc || unreadable)) return;
        await requestLeave({ path, error: listError });
      },

      save: async (text) => {
        if (get().busy || !get().doc || get().dialog) return;
        const owner = identity();
        const pendingLeave = leave;
        if (text !== undefined) get().setText(text);
        // 同じ記事への保存がまだ始まっていなければ、始まった時点の本文を書くのでそれに合流する。
        // 実行中なら、書いている本文が今の本文と同じときだけ合流する。
        const queued = saveRequest;
        if (
          queued && queued.owner.articleIdentity === owner.articleIdentity && queued.owner.generation === owner.generation
          && (queued.leave === pendingLeave || (!pendingLeave && queued.leave?.decision === "cancel"))
          && (queued.text === null || queued.text === get().text)
        ) {
          await queued.done;
          return;
        }
        const request: SaveRequest = {
          owner, leave: pendingLeave, text: null, done: Promise.resolve(),
        };
        request.done = enqueue(async (start) => {
          request.text = start.textSnapshot;
          try {
            // A shortcut queued before the leave dialog can write only if the
            // first choice was Cancel. A retried Discard can prompt again.
            if ((!pendingLeave || pendingLeave.decision === "cancel") && matches(owner) && !get().dialog) {
              await saveAndReport(start);
            }
          } finally {
            if (saveRequest === request) saveRequest = null;
          }
        });
        saveRequest = request;
        await request.done;
      },

      writeAutosave: () => {
        const owner = identity();
        return enqueue(async (start) => {
          if (!matches(owner) || !start.dirty) return true;
          return await backup(start) !== "failed";
        });
      },

      needsLeave: () => pending > 0 || isDirty(get()),
      requestLeave: () => requestLeave(null),
      leaveSave: () => {
        if (get().dialog?.kind !== "leave") return Promise.resolve();
        decide("save");
        return leave?.result.then(() => undefined) ?? Promise.resolve();
      },
      leaveDiscard: () => {
        if (get().dialog?.kind === "leave") decide("discard");
      },

      conflictReload: () => {
        if (answer && get().dialog?.kind === "conflict") {
          decide("reload");
          return Promise.resolve();
        }
        return forDialog("conflict", (start) => reload(start));
      },

      conflictOverwrite: () => {
        if (answer && get().dialog?.kind === "conflict") {
          decide("overwrite");
          return Promise.resolve();
        }
        return forDialog("conflict", async (start, conflict) => { await saveAndReport(start, conflict); });
      },

      restoreAccept: () => forDialog("restore", async (start) => {
        if (!start.doc) return;
        set({ busy: "restoring", error: null });
        try {
          const autosave = await rpc<{ text: string | null }>("autosave.read", { path: start.doc.path });
          if (matches(start) && autosave.text !== null) {
            set({ text: autosave.text, revision: start.revision + 1 });
          }
        } catch (cause) {
          if (matches(start)) set({ error: toRpcError(cause) });
        } finally {
          if (matches(start)) set({ busy: null });
        }
      }),

      restoreDecline: () => {
        void forDialog("restore", (start) => {
          if (start.doc) declinedRestore.add(start.doc.path);
        });
      },

      requestHistoryRestore: (id, label) => {
        const owner = identity();
        void enqueue((start) => {
          if (matches(owner) && start.doc && !get().dialog) set({ dialog: { kind: "history", id, label } });
        });
      },

      confirmHistoryRestore: (saveFirst) => forDialog("history", async (start, dialog) => {
        if (!start.doc) return;
        const path = start.doc.path;
        set({ busy: "restoring", error: null });
        try {
          if (saveFirst && !(await saveAndReport(start))) return;
          await rpc("history.restore", { path, id: dialog.id });
          if (!matches(start)) return;
          declinedRestore.add(path);
          void queryClient.invalidateQueries({ queryKey: ["history.list"] });
          void refreshList();
          await load({ path, error: null });
        } catch (cause) {
          if (matches(start)) set({ error: toRpcError(cause) });
        } finally {
          if (matches(start)) set({ busy: null });
        }
      }),

      retryLoad: async () => {
        const failed = get().loadFailed;
        await enqueue(async () => {
          if (failed && get().loadFailed === failed) await load(failed);
        });
      },

      reloadAfterWrite: (path) => {
        const owner = identity();
        return enqueue(async (start) => {
          if (!matches(owner) || start.doc?.path !== path || start.dirty) return false;
          await load({ path, error: null });
          void refreshList();
          return true;
        });
      },

      reloadCurrent: () => {
        const owner = identity();
        return enqueue(async (start) => {
          if (matches(owner)) await reload(start);
        });
      },

      runForArticle: (owner, command) => enqueue(async (start) => {
        const { doc } = start;
        if (!matches(owner) || !doc) return null;
        const value = await command({
          doc,
          baseline: get().baseline,
          dirty: start.dirty,
          reloadIfClean: async () => {
            if (!matches(start) || isDirty(get())) return false;
            await load({ path: doc.path, error: null });
            void refreshList();
            return true;
          },
        });
        return { value, owner: identity() };
      }),

      dismiss: () => {
        if (answer) decide("cancel");
        else {
          const dialog = get().dialog;
          void enqueue(() => {
            if (get().dialog === dialog) set({ dialog: null });
          });
        }
      },
    };
  });
}
