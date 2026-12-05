import type { Hello } from "./client";
import { toRpcError } from "./error";

const hello: Hello = {
  protocolVersion: 1,
  appVersion: "0.1.0-dev",
  pid: 0,
  projectDir: "/mock/auto-note",
};

// ブラウザ開発(`npm run dev`)用の偽サイドカー。P1 の記事画面が動く範囲をメモリ上で再現する。
interface Revision {
  id: string;
  label: string;
  createdAtMs: number;
  text: string;
}

interface Entry {
  text: string;
  hash: string;
  mtimeMs: number;
  autosave: { text: string; updatedAtMs: number } | null;
  revisions: Revision[];
  /** 読めないファイル(一覧は io の行、get は kind io) */
  unreadable?: boolean;
}

const SAMPLE = "---\ntitle: サンプル記事\nstatus: draft\ntags: [メモ]\n---\n\nブラウザ開発用の偽サイドカーの記事です。\n";

let files = new Map<string, Entry>();
let clock = 0;
let hashSeq = 0;

function now(): number {
  clock = Math.max(clock + 1, Date.now());
  return clock;
}

function entry(text: string): Entry {
  return { text, hash: `mock-${String(++hashSeq)}`, mtimeMs: now(), autosave: null, revisions: [] };
}

/** 偽サイドカーの記事を初期状態に戻す(テスト用)。 */
export function resetMockArticles(): void {
  files = new Map([["articles/サンプル記事.md", entry(SAMPLE)]]);
}
resetMockArticles();

/** 偽サイドカーの記事を読めない状態にする・戻す(一覧の io 行を試す用)。 */
export function setMockArticleUnreadable(path: string, unreadable: boolean): void {
  const file = files.get(path);
  if (file) file.unreadable = unreadable;
}

function fail(kind: string, message: string, details: Record<string, unknown> | null = null): never {
  throw toRpcError({ kind, message, hint: null, retryable: kind === "io", traceId: "0".repeat(32), details });
}

function str(params: Record<string, unknown>, key: string): string {
  const value = params[key];
  if (typeof value !== "string") fail("validation", `${key} が必要です`);
  return value;
}

function find(path: string): Entry {
  const found = files.get(path);
  if (!found) fail("not_found", "記事が見つかりません");
  if (found.unreadable) fail("io", "ファイルを読めませんでした");
  return found;
}

const bytes = (text: string) => new TextEncoder().encode(text).length;

function parse(text: string) {
  const match = /^---\n([\s\S]*?)\n---\n?([\s\S]*)$/.exec(text);
  const front = match?.[1] ?? "";
  const body = match ? (match[2] ?? "") : text;
  const field = (name: string) => new RegExp(`^${name}:\\s*(.*)$`, "m").exec(front)?.[1]?.trim() ?? "";
  const status = field("status");
  return {
    title: field("title"),
    status: ["draft", "ready", "scheduled", "published"].includes(status) ? status : "draft",
    tags: field("tags").replace(/^\[|\]$/g, "").split(",").map((tag) => tag.trim()).filter(Boolean),
    body,
    empty: body.trim() === "",
  };
}

function ref(path: string, file: Entry) {
  return {
    path,
    name: path.slice(path.lastIndexOf("/") + 1),
    absPath: `${hello.projectDir}/${path}`,
    hash: file.hash,
    mtimeMs: file.mtimeMs,
    sizeBytes: bytes(file.text),
  };
}

function parseError(text: string) {
  return parse(text).empty ? { reason: "empty_body", message: "本文が空です" } : null;
}

function autosaveStatus(file: Entry) {
  const saved = file.autosave;
  const newer = saved !== null && saved.updatedAtMs > file.mtimeMs;
  return {
    exists: saved !== null,
    sizeBytes: saved ? bytes(saved.text) : 0,
    updatedAtMs: saved?.updatedAtMs ?? null,
    newerThanArticle: newer,
    restorable: newer && saved.text !== file.text,
  };
}

function write(path: string, file: Entry, text: string, label: string): string {
  const id = `${String(now())}-${label}-${ref(path, file).name}`;
  file.revisions.unshift({ id, label, createdAtMs: clock, text: file.text });
  file.text = text;
  file.hash = `mock-${String(++hashSeq)}`;
  file.mtimeMs = now();
  return id;
}

const methods: Record<string, (params: Record<string, unknown>) => unknown> = {
  "system.status": () => ({ ...hello }),

  "articles.list": (params) => {
    const query = typeof params.query === "string" ? params.query.trim().toLowerCase() : "";
    const status = typeof params.status === "string" ? params.status : "all";
    const all = [...files].map(([path, file]) => {
      const parsed = parse(file.text);
      const { name, mtimeMs, sizeBytes } = ref(path, file);
      return {
        path,
        name,
        mtimeMs,
        sizeBytes,
        title: parsed.title || name,
        status: parsed.status,
        scheduled: "",
        tags: parsed.tags,
        summary: "",
        bodyChars: parsed.body.trim().length,
        issues: { errors: 0, warnings: 0 },
        error: file.unreadable ? { reason: "io", message: "ファイルを読めませんでした" } : parseError(file.text),
      };
    });
    const items = all
      .filter((item) => status === "all" || item.status === status)
      .filter((item) => query === "" || [item.title, ...item.tags].some((value) => value.toLowerCase().includes(query)))
      .sort((a, b) => b.mtimeMs - a.mtimeMs);
    return { items, total: items.length, totalAll: all.length };
  },

  "articles.get": (params) => {
    const path = str(params, "path");
    const file = find(path);
    return { ...ref(path, file), text: file.text, newline: "lf", bom: false, parseError: parseError(file.text), autosave: autosaveStatus(file) };
  },

  "articles.save": (params) => {
    const path = str(params, "path");
    const text = str(params, "text");
    const file = files.get(path);
    const baseHash = params.baseHash ?? null;
    if ((file?.hash ?? null) !== baseHash) {
      fail("conflict", "ファイルが別の場所で変更されました", { baseHash, currentHash: file?.hash ?? null });
    }
    const changed = file?.text !== text;
    let revisionId: string | null = null;
    let saved: Entry;
    if (!file) {
      saved = entry(text);
      files.set(path, saved);
    } else {
      if (changed) revisionId = write(path, file, text, "save");
      saved = file;
    }
    saved.autosave = null;
    return { ...ref(path, saved), changed, revisionId, autosaveCleared: true, parseError: parseError(text) };
  },

  "articles.create": (params) => {
    const title = str(params, "title").trim();
    if (title === "" || /[\\/]/.test(title)) fail("validation", "タイトルに使えない文字があります");
    let path = `articles/${title}.md`;
    for (let n = 2; files.has(path); n += 1) path = `articles/${title}-${String(n)}.md`;
    const file = entry(`---\ntitle: ${title}\nstatus: draft\n---\n\n本文\n`);
    files.set(path, file);
    return ref(path, file);
  },

  "autosave.write": (params) => {
    const file = find(str(params, "path"));
    const text = str(params, "text");
    if (text === file.text) {
      file.autosave = null;
      return { written: false, cleared: true, sizeBytes: 0, updatedAtMs: null };
    }
    file.autosave = { text, updatedAtMs: now() };
    return { written: true, cleared: false, sizeBytes: bytes(text), updatedAtMs: file.autosave.updatedAtMs };
  },

  "autosave.read": (params) => {
    const file = find(str(params, "path"));
    return { ...autosaveStatus(file), text: file.autosave?.text ?? null };
  },

  "autosave.clear": (params) => {
    const file = find(str(params, "path"));
    const cleared = file.autosave !== null;
    file.autosave = null;
    return { cleared };
  },

  "history.list": (params) => {
    const path = str(params, "path");
    const file = find(path);
    return {
      revisions: file.revisions.map(({ id, label, createdAtMs, text }) => ({ id, label, createdAtMs, sizeBytes: bytes(text) })),
      dirAbsPath: `${hello.projectDir}/.auto-note/history/${ref(path, file).name}`,
    };
  },

  "history.read": (params) => {
    const id = str(params, "id");
    const revision = find(str(params, "path")).revisions.find((item) => item.id === id);
    if (!revision) fail("not_found", "履歴が見つかりません");
    return { id, text: revision.text };
  },

  "history.restore": (params) => {
    const path = str(params, "path");
    const file = find(path);
    const id = str(params, "id");
    const revision = file.revisions.find((item) => item.id === id);
    if (!revision) fail("not_found", "履歴が見つかりません");
    const beforeRestoreId = write(path, file, revision.text, "before-restore");
    return { ...ref(path, file), beforeRestoreId };
  },

  "preview.render": (params) => {
    const text = str(params, "text");
    const parsed = parse(text);
    if (parsed.empty) {
      return {
        title: null, bodyMarkdown: null, tags: null, hashtags: null, summary: null, cover: null, stats: null, issues: null,
        parseError: parseError(text),
      };
    }
    return {
      title: parsed.title,
      bodyMarkdown: parsed.body,
      tags: parsed.tags,
      hashtags: parsed.tags.map((tag) => `#${tag}`).join(" "),
      summary: "",
      cover: "",
      stats: { bodyChars: parsed.body.trim().length, lines: parsed.body.split("\n").length, readingMinutes: 1 },
      issues: [],
      parseError: null,
    };
  },
};

export function mockRpc(method: string, params: Record<string, unknown> = {}): Promise<unknown> {
  const handler = methods[method];
  if (handler) {
    try {
      return Promise.resolve(handler(params));
    } catch (error) {
      return Promise.reject(error instanceof Error ? error : toRpcError(error));
    }
  }

  const reserved = method === "system.hello" || method === "system.shutdown";
  const error = toRpcError({
    kind: reserved ? "validation" : "not_found",
    message: reserved ? "サイドカーの起動・終了用メソッドはフロントエンドから呼び出せません" : "メソッドが見つかりません",
    hint: null,
    retryable: false,
    traceId: "00000000000000000000000000000000",
    details: null,
  });
  return Promise.reject(error);
}
