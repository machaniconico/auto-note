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
  revisions: Revision[];
  /** 読めないファイル(一覧は io の行、get は kind io) */
  unreadable?: boolean;
}

const SAMPLE = "---\ntitle: サンプル記事\nstatus: draft\ntags: [メモ]\n---\n\nブラウザ開発用の偽サイドカーの記事です。\n";

let files = new Map<string, Entry>();
const drafts = new Map<string, { text: string; updatedAtMs: number }>();
let clock = 0;
let hashSeq = 0;

function now(): number {
  clock = Math.max(clock + 1, Date.now());
  return clock;
}

function entry(text: string): Entry {
  return { text, hash: (++hashSeq).toString(16).padStart(64, "0"), mtimeMs: now(), revisions: [] };
}

/** 偽サイドカーの記事を初期状態に戻す(テスト用)。 */
export function resetMockArticles({ empty = false } = {}): void {
  drafts.clear();
  files = new Map(empty ? [] : [["articles/サンプル記事.md", entry(SAMPLE)]]);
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

type Params = Record<string, unknown>;
type Validator = (value: unknown) => boolean;
const string: Validator = (value) => typeof value === "string";
const hash: Validator = (value) => typeof value === "string" && /^[0-9a-f]{64}$/.test(value);
const oneOf = (...choices: string[]): Validator => (value) => typeof value === "string" && choices.includes(value);
const optional = (validate: Validator): Validator => (value) => value === undefined || validate(value);
const integer = (min: number, max = Infinity): Validator =>
  (value) => typeof value === "number" && Number.isInteger(value) && value >= min && value <= max;
const statuses = ["draft", "ready", "scheduled", "published"];
const pathFields = { path: string };
const textFields = { ...pathFields, text: string };
const revisionFields = { ...pathFields, id: string };
const hashFields = { ...pathFields, baseHash: hash };
const schemas: Record<string, Record<string, Validator>> = {
  "articles.list": {
    query: optional(string),
    status: optional(oneOf("all", ...statuses)),
    sort: optional(oneOf("mtime_desc", "mtime_asc", "title_asc")),
    limit: optional(integer(1, 1000)),
    offset: optional(integer(0)),
  },
  "articles.get": pathFields,
  "articles.save": { ...textFields, baseHash: (value) => value === null || hash(value) },
  "articles.create": {
    title: string,
    tags: optional((value) => value === null || (Array.isArray(value) && value.every(string))),
    template: optional(string),
  },
  "articles.duplicate": pathFields,
  "articles.templates": {},
  "articles.setStatus": { ...hashFields, status: oneOf(...statuses) },
  "articles.markPublished": { ...hashFields, url: optional(string) },
  "articles.copyText": { ...pathFields, part: oneOf("body", "tags", "full") },
  "articles.exportCsv": {},
  "articles.dashboard": {},
  "autosave.read": pathFields,
  "autosave.write": textFields,
  "autosave.clear": pathFields,
  "history.list": { ...pathFields, ensureDir: optional((value) => typeof value === "boolean") },
  "history.read": revisionFields,
  "history.restore": revisionFields,
  "preview.render": textFields,
};

function validateParams(params: unknown, schema: Record<string, Validator>) {
  if (typeof params !== "object" || params === null || Array.isArray(params)) {
    fail("validation", "params にはオブジェクトを指定してください。");
  }
  const input = params as Params;
  const invalid = Object.entries(schema).filter(([key, validate]) => !validate(input[key])).map(([key]) => key);
  const extra = Object.keys(input).filter((key) => !Object.hasOwn(schema, key));
  const fields = [...invalid, ...extra].map((key) => [key]);
  if (fields.length) fail("validation", "params の内容が正しくありません。", { fields });
}

function validatePath(path: string) {
  const parts = path.split("/");
  let reason: string | undefined;
  if (!path || /[\p{Cc}\p{Cs}]/u.test(path)) reason = "malformed";
  else if (/^(?:[\\/]|[a-z]:)/i.test(path)) reason = "absolute";
  else if (/[\\:]/.test(path) || parts.includes("") || parts.includes(".")) reason = "malformed";
  else if (parts.includes("..")) reason = "traversal";
  else if (parts[0] !== "articles") reason = "outside_articles";
  else if (parts.length !== 2) reason = "not_direct_child";
  else if (!/^.+\.md$/i.test(parts[1] ?? "")) reason = "extension";
  if (reason) fail("validation", "記事パスの形式が正しくありません。", { reason });
}

function readable(path: string): Entry | undefined {
  const file = files.get(path);
  if (file?.unreadable) fail("io", "ファイルを読めませんでした");
  if (file) checkSize(file.text);
  return file;
}

function find(path: string): Entry {
  const file = readable(path);
  if (!file) fail("not_found", "記事が見つかりません");
  return file;
}

const bytes = (text: string) => new TextEncoder().encode(text).length;
const MAX_BYTES = 4 * 1024 * 1024;

function checkSize(text: string) {
  if (bytes(text) > MAX_BYTES) {
    fail("validation", "ファイルまたは本文がサイズ上限を超えています。", { reason: "too_large", maxBytes: MAX_BYTES });
  }
}

function input(text: string): string {
  const normalized = text.replace(/\r\n?/g, "\n").replace(/^\uFEFF/, "");
  if (/\p{Cs}/u.test(normalized)) {
    fail("validation", "UTF-8 で保存できない文字が含まれています。", { reason: "encoding" });
  }
  checkSize(normalized);
  return normalized;
}

function parse(text: string) {
  const match = /^---\n([\s\S]*?)\n---\n?([\s\S]*)$/.exec(text);
  const front = match?.[1] ?? "";
  const body = match ? (match[2] ?? "") : text;
  const field = (name: string) => new RegExp(`^${name}:\\s*(.*)$`, "m").exec(front)?.[1]?.trim() ?? "";
  const status = field("status");
  return {
    title: field("title").replace(/^"(.*)"$/, "$1"),
    summary: field("summary"),
    scheduled: field("scheduled"),
    cover: field("cover"),
    publishedAt: field("published_at"),
    publishedUrl: field("published_url"),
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

function autosaveStatus(path: string) {
  const file = files.get(path);
  const saved = drafts.get(path);
  const newer = !!saved && (!file || saved.updatedAtMs > file.mtimeMs);
  return {
    exists: saved !== undefined,
    sizeBytes: saved ? bytes(saved.text) : 0,
    updatedAtMs: saved?.updatedAtMs ?? null,
    newerThanArticle: newer,
    restorable: newer && saved.text !== "" && (file?.unreadable || saved.text !== file?.text),
  };
}

function write(path: string, file: Entry, text: string, label: string): string {
  const id = `${String(now())}-${label}-${ref(path, file).name}`;
  file.revisions.unshift({ id, label, createdAtMs: clock, text: file.text });
  replaceText(file, text);
  return id;
}

function replaceText(file: Entry, text: string) {
  file.text = text;
  file.hash = (++hashSeq).toString(16).padStart(64, "0");
  file.mtimeMs = now();
}

function checkBase(file: Entry | undefined, baseHash: unknown) {
  if ((file?.hash ?? null) !== baseHash) {
    fail("conflict", "ファイルが別の場所で変更されました", {
      baseHash, currentHash: file?.hash ?? null, currentMtimeMs: file?.mtimeMs ?? null,
      currentSizeBytes: file ? bytes(file.text) : null,
    });
  }
}

function metadata(text: string) {
  const error = parseError(text);
  const { title, status, tags, summary, scheduled, cover, publishedAt, publishedUrl } = parse(text);
  const meta = error ? null : { title, status, tags, summary, scheduled, cover, publishedAt, publishedUrl };
  return { meta, parseError: error };
}

function revisionFor(path: string, id: string): Revision {
  if (id === "." || id === ".." || /[\\/]/.test(id)) {
    fail("validation", "履歴 ID の形式が正しくありません。", { reason: "malformed_id" });
  }
  const revision = files.get(path)?.revisions.find((item) => item.id === id);
  if (!revision) fail("not_found", "履歴が見つかりません");
  checkSize(revision.text);
  return revision;
}

const templates = [
  { key: "standard", label: "標準" },
  { key: "howto", label: "手順・解説" },
  { key: "review", label: "レビュー" },
  { key: "announcement", label: "告知" },
  { key: "diary", label: "日記・振り返り" },
];

function parsedArticle(file: Entry) {
  const error = parseError(file.text);
  if (error) fail("article_parse", error.message, { reason: error.reason });
  return parse(file.text);
}

function articleCount(): number {
  if (files.size === 0) fail("validation", "記事がありません。", { reason: "no_articles" });
  return files.size;
}

function updateStatus(params: Params, status: string, publishedUrl?: string) {
  const path = params.path as string;
  const file = readable(path);
  checkBase(file, params.baseHash);
  if (!file) fail("not_found", "記事が見つかりません");
  const parsed = parsedArticle(file);
  const publication = publishedUrl === undefined ? "" : `published_url: ${JSON.stringify(publishedUrl)}\n`;
  const body = file.text.replace(/^---\n[\s\S]*?\n---\n?/, "");
  const front = /^---\n([\s\S]*?)\n---/.exec(file.text)?.[1] ?? `title: ${JSON.stringify(parsed.title)}`;
  const fields = front.split("\n").filter((line) => !/^status:/.test(line) && !(publication && /^published_url:/.test(line)));
  const text = `---\n${fields.join("\n")}\nstatus: ${status}\n${publication}---\n${body}`;
  checkSize(text);
  replaceText(file, text);
  return ref(path, file);
}

const methods: Record<string, (params: Record<string, unknown>) => unknown> = {
  "system.status": () => ({ ...hello }),

  "articles.list": (params) => {
    const query = ((params.query as string | undefined) ?? "").trim().toLowerCase();
    const status = params.status ?? "all";
    const sort = params.sort ?? "mtime_desc";
    const offset = (params.offset as number | undefined) ?? 0;
    const limit = (params.limit as number | undefined) ?? 500;
    const all = [...files].map(([path, file]) => {
      const { name, mtimeMs, sizeBytes } = ref(path, file);
      const error = sizeBytes > MAX_BYTES ? { reason: "too_large", message: "ファイルが大きすぎます" }
        : file.unreadable ? { reason: "io", message: "ファイルを読めませんでした" } : parseError(file.text);
      const common = { path, name, mtimeMs, sizeBytes };
      if (error) {
        return { ...common, title: name, status: null, scheduled: "", tags: [], summary: "", bodyChars: null, issues: null, error };
      }
      const parsed = parse(file.text);
      return {
        ...common,
        title: parsed.title || name, status: parsed.status, scheduled: parsed.scheduled,
        tags: parsed.tags, summary: parsed.summary, bodyChars: parsed.body.trim().length,
        issues: { errors: 0, warnings: 0 }, error: null,
      };
    });
    const compare = (a: string, b: string) => a < b ? -1 : Number(a > b);
    const items = all
      .filter((item) => item.error || (
        (status === "all" || item.status === status) &&
        [item.title, item.name, item.summary, ...item.tags, item.status, item.scheduled].join(" ").toLowerCase().includes(query)
      ))
      .sort((a, b) => {
        const order = sort === "title_asc" ? compare(a.title.toLowerCase(), b.title.toLowerCase())
          : (a.mtimeMs - b.mtimeMs) * (sort === "mtime_asc" ? 1 : -1);
        return order || compare(a.path, b.path);
      });
    return { items: items.slice(offset, offset + limit), total: items.length, totalAll: all.length };
  },

  "articles.get": (params) => {
    const path = params.path as string;
    const file = find(path);
    return { ...ref(path, file), text: file.text, newline: "lf", bom: false, ...metadata(file.text), autosave: autosaveStatus(path) };
  },

  "articles.save": (params) => {
    const path = params.path as string;
    const text = input(params.text as string);
    const file = readable(path);
    checkBase(file, params.baseHash);
    const changed = file?.text !== text;
    let revisionId: string | null = null;
    let saved: Entry;
    if (!file) {
      saved = entry(text);
      files.set(path, saved);
    } else {
      if (changed) revisionId = write(path, file, text, "save");
      else file.mtimeMs = now();
      saved = file;
    }
    drafts.delete(path);
    return { ...ref(path, saved), changed, revisionId, autosaveCleared: true, ...metadata(text) };
  },

  "articles.create": (params) => {
    const title = (params.title as string).trim();
    if (!title) fail("validation", "記事タイトルを入力してください。", { reason: "empty_title" });
    const template = params.template ?? "standard";
    if (!templates.some(({ key }) => key === template)) {
      fail("validation", "指定されたテンプレートがありません。", { reason: "unknown_template" });
    }
    const tags = (params.tags as string[] | null | undefined) ?? [];
    const text = input(`---\ntitle: ${JSON.stringify(title)}\nstatus: draft\ntags: ${JSON.stringify(tags)}\n---\n\n本文\n`);
    const stem = title.normalize("NFKC").replace(/[\p{Cc}\p{Cs}<>:"/\\|?*\s.]+/gu, "-").replace(/^-+|-+$/g, "").toLowerCase() || "note";
    let path = `articles/${stem}.md`;
    for (let n = 2; files.has(path); n += 1) path = `articles/${stem}-${String(n)}.md`;
    const file = entry(text);
    files.set(path, file);
    return ref(path, file);
  },

  "articles.duplicate": (params) => {
    const path = params.path as string;
    const file = find(path);
    parsedArticle(file);
    let copy = `${path.slice(0, -3)}-copy.md`;
    for (let n = 2; files.has(copy); n += 1) copy = `${path.slice(0, -3)}-copy-${String(n)}.md`;
    const duplicated = entry(file.text);
    files.set(copy, duplicated);
    return ref(copy, duplicated);
  },

  "articles.templates": () => ({ templates }),
  "articles.setStatus": (params) => updateStatus(params, params.status as string),
  "articles.markPublished": (params) => updateStatus(params, "published", (params.url as string | undefined) ?? ""),
  "articles.copyText": (params) => {
    const { body, tags, title } = parsedArticle(find(params.path as string));
    if (params.part === "tags") return { text: tags.map((tag) => `#${tag}`).join(" ") };
    return { text: params.part === "full" ? `${title}\n\n${body}` : body };
  },
  "articles.exportCsv": () => {
    articleCount();
    const date = new Date(now());
    const pad = (value: number) => String(value).padStart(2, "0");
    const year = String(date.getFullYear()).padStart(4, "0");
    const day = `${year}${pad(date.getMonth() + 1)}${pad(date.getDate())}`;
    const time = `${pad(date.getHours())}${pad(date.getMinutes())}${pad(date.getSeconds())}`;
    const name = `article-inventory-${day}-${time}.csv`;
    const relPath = `.auto-note/reports/${name}`;
    return { absPath: `${hello.projectDir}/${relPath}`, relPath, name };
  },
  "articles.dashboard": () => {
    const relPath = ".auto-note/dashboard.html";
    return { absPath: `${hello.projectDir}/${relPath}`, relPath, count: articleCount() };
  },

  "autosave.write": (params) => {
    const path = params.path as string;
    const text = input(params.text as string);
    const file = readable(path);
    if (text === file?.text) {
      drafts.delete(path);
      return { written: false, cleared: true, sizeBytes: 0, updatedAtMs: null };
    }
    const updatedAtMs = now();
    drafts.set(path, { text, updatedAtMs });
    return { written: true, cleared: false, sizeBytes: bytes(text), updatedAtMs };
  },

  "autosave.read": (params) => {
    const path = params.path as string;
    return { ...autosaveStatus(path), text: drafts.get(path)?.text ?? null };
  },

  "autosave.clear": (params) => {
    return { cleared: drafts.delete(params.path as string) };
  },

  "history.list": (params) => {
    const path = params.path as string;
    const file = files.get(path);
    const name = path.slice("articles/".length);
    return {
      revisions: (file?.revisions ?? []).map(({ id, label, createdAtMs, text }) => ({ id, label, createdAtMs, sizeBytes: bytes(text) })),
      dirAbsPath: `${hello.projectDir}/.auto-note/history/${name}`,
    };
  },

  "history.read": (params) => {
    const { id, text } = revisionFor(params.path as string, params.id as string);
    return { id, text };
  },

  "history.restore": (params) => {
    const path = params.path as string;
    const revision = revisionFor(path, params.id as string);
    const file = find(path);
    const beforeRestoreId = write(path, file, revision.text, "before-restore");
    return { ...ref(path, file), beforeRestoreId };
  },

  "preview.render": (params) => {
    const text = input(params.text as string);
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
      summary: parsed.summary,
      cover: parsed.cover,
      stats: { bodyChars: parsed.body.trim().length, lines: parsed.body.split("\n").length, readingMinutes: 1 },
      issues: [],
      parseError: null,
    };
  },
};

export function mockRpc(method: string, params: Record<string, unknown> = {}): Promise<unknown> {
  const handler = Object.hasOwn(methods, method) ? methods[method] : undefined;
  if (handler) {
    try {
      const schema = schemas[method];
      if (schema) {
        validateParams(params, schema);
        if (typeof params.path === "string") validatePath(params.path);
      }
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
