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
const importedImages = new Set<string>();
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
  importedImages.clear();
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
const boolean: Validator = (value) => typeof value === "boolean";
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
  "quality.run": {},
  "check.article": pathFields,
  "check.all": {},
  "review.article": pathFields,
  "review.all": {},
  "review.improvementPlan": pathFields,
  "review.actionPlan": {},
  "publishReady.check": { ...pathFields, helper: optional(boolean) },
  "publishReady.list": {},
  "publishReady.generateHelper": pathFields,
  "publishReady.mark": hashFields,
  "publishReady.runNext": { ...pathFields, articleFocus: optional(boolean) },
  "publishReady.queue": {},
  "articles.updateMeta": { ...hashFields, title: string, summary: string, tags: string, cover: string },
  "images.check": pathFields,
  "images.checkAll": {},
  "images.insert": { ...pathFields, sourceAbsPath: string, altText: string, optimize: optional(boolean) },
  "images.setCover": { ...hashFields, relativePath: string },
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


// --- P2: チェック系。サイドカーと同じ形の結果を、記事の frontmatter と本文から簡易に作る。 ---
type Level = "success" | "info" | "warning" | "error";
type Check = { name: string; status: "pass" | "info" | "warn" | "fail"; message: string };
/** サイドカーの `SUPPORTED_IMAGE_SUFFIXES`(images.py) */
const IMAGE_SUFFIXES = [".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"];
const REMOTE = /^https?:\/\//i;

function imageRefs(body: string): string[] {
  return [...body.matchAll(/!\[[^\]]*\]\(([^)\s]+)\)/g)].map((match) => (match[1] ?? "").trim().replace(/^["']+|["']+$/g, ""))
    .filter(Boolean);
}

/** 記事からの相対参照を、プロジェクトからの相対パスにする。 */
function resolveRef(path: string, value: string): string {
  const parts: string[] = path.split("/").slice(0, -1);
  for (const part of value.split("/")) {
    if (part === "..") parts.pop();
    else if (part !== "." && part !== "") parts.push(part);
  }
  return parts.join("/");
}

function missingImages(path: string, body: string): string[] {
  return imageRefs(body).filter((ref) => !REMOTE.test(ref) && !importedImages.has(resolveRef(path, ref)));
}

function requireParsed(file: Entry): Entry {
  const error = parseError(file.text);
  if (error) fail("article_parse", error.message, { reason: error.reason });
  return file;
}

function checked(path: string): Entry {
  return requireParsed(find(path));
}

function reportArticles() {
  return [...files.keys()].map((path) => [path, find(path)] as const);
}

/** Python の `Path(name).stem` / `.suffix` */
function splitName(name: string): [string, string] {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? [name.slice(0, dot), name.slice(dot)] : [name, ""];
}

/** サイドカーの `images._safe_filename` */
function safeFilename(name: string): string {
  const [stem, suffix] = splitName(name);
  const safe = stem.replace(/[^A-Za-z0-9_.-]+/g, "-").replace(/^-+|-+$/g, "") || "image";
  return `${safe}${suffix.toLowerCase()}`;
}

/** サイドカーの `settings.parse_tags` */
function parseTags(value: string): string[] {
  const tags: string[] = [];
  for (const item of value.replace(/#/g, ",").split(",")) {
    const tag = item.trim().replace(/^#+/, "");
    if (tag && !tags.includes(tag)) tags.push(tag);
  }
  return tags;
}

function articleChecks(path: string, file: Entry): Check[] {
  const parsed = parse(file.text);
  const checks: Check[] = [
    parsed.title === ""
      ? { name: "article", status: "fail", message: "タイトルが空です" }
      : { name: "article", status: "pass", message: "タイトルがあります" },
    parsed.body.trim().length < 20
      ? { name: "article check", status: "warn", message: "本文が短すぎます" }
      : { name: "article check", status: "pass", message: "本文の長さは十分です" },
  ];
  const missing = missingImages(path, parsed.body);
  // サイドカーでは見つからない画像は記事チェックのエラーで、公開準備を止める。
  checks.push(missing.length
    ? { name: "article review", status: "fail", message: `画像ファイルが見つかりません: ${missing.join(", ")}` }
    : { name: "article review", status: "pass", message: "画像参照に問題はありません" });
  checks.push({ name: "posting helper", status: "info", message: "投稿用ヘルパーは未生成です" });
  checks.push(parsed.status === "draft"
    ? { name: "mark ready", status: "warn", message: "状態が下書きです" }
    : { name: "mark ready", status: "pass", message: "状態は公開待ち以降です" });
  return checks;
}

const levelOf = (checks: Check[]): Level =>
  checks.some((check) => check.status === "fail") ? "error" : checks.some((check) => check.status === "warn") ? "warning" : "success";

const itemLabels = { pass: "OK", info: "INFO", warn: "WARN", fail: "NG" } as const;
const verdicts = { success: "READY", warning: "CHECK", error: "BLOCKED", info: "READY" } as const;

function checkLines(checks: Check[]): string {
  return checks.map((check) => `[${itemLabels[check.status]}] ${check.name}: ${check.message}`).join("\n");
}

function publishReadyReport(path: string, file: Entry, helper: boolean) {
  const checks = articleChecks(path, file);
  const level = levelOf(checks);
  const helperAbsPath = helper ? `${hello.projectDir}/.auto-note/publish-ready/${ref(path, file).name.replace(/\.md$/i, "")}.html` : undefined;
  return {
    text: `Publish ready: ${path}\nVerdict: ${verdicts[level]}\n${checkLines(checks)}\n`,
    level,
    verdict: verdicts[level],
    items: checks.map((check) => ({ name: check.name, status: check.status, label: itemLabels[check.status], next: check.message })),
    ...(helperAbsPath ? { helperAbsPath } : {}),
  };
}

function nextAction(item: Check, path: string, status: string, scheduled: string) {
  if (item.name === "workflow") {
    const id = status === "scheduled" && scheduled === "" ? "focusSchedule" : status === "draft" ? "publishReady.mark" : "focusStatus";
    return { id, params: { path } };
  }
  const ids: Record<string, string> = {
    article: "articles.updateMeta", "article check": "check.article", "article review": "review.article", "mark ready": "publishReady.mark",
  };
  const id = ids[item.name];
  if (id === undefined) return { id: "showReport", params: { method: "publishReady.check", path, helper: true } };
  return { id, params: { path } };
}

function reviewOf(path: string, file: Entry) {
  const checks = articleChecks(path, file).filter((check) => check.status === "warn" || check.status === "fail");
  const score = 100 - checks.reduce((sum, check) => sum + (check.status === "fail" ? 30 : 10), 0);
  const items = checks.map((check) => ({
    category: check.name, level: check.status === "fail" ? "fix" : "check", message: check.message, action: "記事を直す", penalty: check.status === "fail" ? 30 : 10,
  }));
  const needsFix = items.some((item) => item.level === "fix");
  return { path, title: parse(file.text).title || ref(path, file).name, status: parse(file.text).status, score, ready: score >= 80 && !needsFix, needsFix, items };
}

function reviewText(entries: ReturnType<typeof reviewOf>[]): string {
  if (entries.length === 0) return "記事レビュー対象がありません。";
  return entries.map((entry) => [
    `Article review: ${entry.path}`,
    `Score: ${String(entry.score)}/100 [${entry.ready ? "READY" : "NEEDS WORK"}]`,
    `Title: ${entry.title}`,
    ...entry.items.map((item) => `- [${item.level}] ${item.category}: ${item.message}`),
    "",
  ].join("\n")).join("\n");
}

function sortedReviews() {
  const articles = reportArticles();
  if (articles.some(([, file]) => parseError(file.text))) return [];
  return articles.map(([path, file]) => reviewOf(path, file))
    .sort((a, b) => Number(a.ready) - Number(b.ready) || Number(!a.needsFix) - Number(!b.needsFix) || a.score - b.score || a.title.localeCompare(b.title));
}

interface ImageRef { name: string; kind: string; detail: string; remote: boolean; ok: boolean }

function imageRefsOf(path: string, file: Entry): ImageRef[] {
  const { cover, body } = parse(file.text);
  const name = ref(path, file).name;
  return [...(cover ? [["cover", cover] as const] : []), ...imageRefs(body).map((value) => ["body", value] as const)]
    .map(([kind, value]) => {
      const remote = REMOTE.test(value);
      const local = resolveRef(path, value);
      return { name, kind, remote, detail: remote ? value : `${hello.projectDir}/${local}`, ok: remote || importedImages.has(local) };
    });
}

/** サイドカーの `images.format_image_report`(画像の大きさと形式は持たないので省く) */
function imageReport(refs: ImageRef[]) {
  const missing = refs.filter((item) => !item.ok).length;
  const remote = refs.filter((item) => item.remote).length;
  const text = refs.length === 0 ? "画像参照はありません。" : [
    `画像チェック: ${String(refs.length)}件 / 欠落 ${String(missing)}件 / 大きめ 0件 / 外部URL ${String(remote)}件`,
    "",
    ...refs.map((item) => `[${item.ok ? "OK" : "NG"}] ${item.name} ${item.kind}: ${item.detail}`),
  ].join("\n");
  return { text, level: (missing ? "warning" : "success") as Level, missing };
}

/** frontmatter の指定キーだけを入れ替える。本文は一切触らない。 */
function setFields(text: string, fields: Record<string, string>): string {
  const match = /^---\n([\s\S]*?)\n---\n?([\s\S]*)$/.exec(text);
  const front = (match?.[1] ?? "").split("\n").filter((line) => !Object.keys(fields).some((key) => line.startsWith(`${key}:`)));
  const lines = Object.entries(fields).filter(([, value]) => value !== "").map(([key, value]) => `${key}: ${value}`);
  const next = `---\n${[...lines, ...front].join("\n")}\n---\n${match ? (match[2] ?? "") : text}`;
  checkSize(next);
  return next;
}

function writeFields(params: Params, label: string, fields: Record<string, string>) {
  const path = params.path as string;
  const file = find(path);
  checkBase(file, params.baseHash);
  write(path, file, setFields(file.text, fields), label);
  return file.hash;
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


  "quality.run": () => {
    const checks = reportArticles().flatMap(([path, file]) => articleChecks(path, file)).filter((check) => check.name !== "posting helper");
    const counts = {
      ok: checks.filter((check) => check.status === "pass").length,
      warn: checks.filter((check) => check.status === "warn").length,
      fail: checks.filter((check) => check.status === "fail").length,
    };
    return { text: `Quality checks\n${checkLines(checks)}\n`, level: levelOf(checks), counts };
  },

  "check.article": (params) => {
    const path = params.path as string;
    const checks = articleChecks(path, checked(path)).filter((check) => check.name === "article" || check.name === "article check");
    return { text: `Article check: ${path}\n${checkLines(checks)}\n`, level: levelOf(checks) === "success" ? "success" : "warning", ok: levelOf(checks) === "success" };
  },
  "check.all": () => {
    articleCount();
    const reports = reportArticles().map(([path, file]) => ({ path, checks: articleChecks(path, requireParsed(file)).slice(0, 2) }));
    const lines = reports.map(({ path, checks }) => `${path}: ${checkLines(checks).replace(/\n/g, " / ")}`);
    const issues = reports.some(({ checks }) => checks.some((check) => check.status !== "pass"));
    return { text: `${lines.join("\n")}\n`, level: issues ? "warning" : "success", count: files.size };
  },

  "review.article": (params) => {
    const path = params.path as string;
    const item = reviewOf(path, checked(path));
    return { text: reviewText([item]), level: item.needsFix ? "warning" : "success", item };
  },
  "review.all": () => {
    const items = sortedReviews();
    return { text: reviewText(items), level: items.length === 0 ? "info" : items.some((item) => item.needsFix) ? "warning" : "success", items };
  },
  "review.improvementPlan": (params) => {
    const path = params.path as string;
    const entry = reviewOf(path, checked(path));
    const text = `Improvement plan: ${path}\n${entry.items.map((item) => `- ${item.category}: ${item.message} -> ${item.action}`).join("\n") || "改善項目はありません。"}\n`;
    return { text, level: entry.needsFix ? "error" : entry.items.length ? "warning" : "success", ready: entry.items.length === 0 };
  },
  "review.actionPlan": () => {
    const steps = sortedReviews().flatMap((entry) => entry.items.map((item) => `- ${entry.path}: ${item.message}`));
    return { text: `Action plan\n${steps.join("\n") || "対応が必要な項目はありません。"}\n`, level: steps.length ? "warning" : "success" };
  },

  "publishReady.check": (params) => {
    const path = params.path as string;
    return publishReadyReport(path, checked(path), params.helper === true);
  },
  "publishReady.generateHelper": (params) => {
    const path = params.path as string;
    return publishReadyReport(path, checked(path), true);
  },
  "publishReady.list": () => ({
    items: reportArticles().filter(([, file]) => !parseError(file.text)).map(([path, file]) => {
      const report = publishReadyReport(path, file, false);
      return { path, title: parse(file.text).title || ref(path, file).name, verdict: report.verdict, level: report.level };
    }),
  }),
  "publishReady.mark": (params) => {
    const path = params.path as string;
    checkBase(find(path), params.baseHash);
    // サイドカーと同じく、NG が残る記事は書き換えず before-status の履歴も作らない。
    const blocked = articleChecks(path, checked(path)).some((check) => check.status === "fail");
    if (!blocked) writeFields(params, "before-status", { status: "ready" });
    const marked = find(path);
    const checks: Check[] = [
      ...articleChecks(path, marked).filter((check) => check.name !== "mark ready"),
      blocked
        ? { name: "mark ready", status: "fail", message: "not updated because blocking issues remain" }
        : { name: "mark ready", status: "pass", message: "status updated to ready" },
    ];
    const level: Level = blocked ? "error" : "success";
    return { text: `Publish ready: ${path}\nVerdict: ${verdicts[levelOf(checks)]}\n${checkLines(checks)}\n`, level, newHash: marked.hash };
  },
  "publishReady.runNext": (params) => {
    const path = params.path as string;
    const file = checked(path);
    const item = articleChecks(path, file).find((check) => check.status !== "pass") ?? articleChecks(path, file)[0];
    if (params.articleFocus === true) {
      if (reviewOf(path, file).items.length > 0) {
        return { action: { id: "showReport", params: { method: "review.improvementPlan", path } } };
      }
      const { helperAbsPath } = publishReadyReport(path, file, true);
      return { action: { id: "openHelper", params: { absPath: helperAbsPath } } };
    }
    const { status, scheduled } = parse(file.text);
    return { action: nextAction(item ?? { name: "", status: "pass", message: "" }, path, status, scheduled) };
  },
  "publishReady.queue": () => {
    const lines = reportArticles().map(([path, file]) => `${path}: ${publishReadyReport(path, file, false).verdict}`);
    return { text: `Publish queue\n${lines.join("\n")}\n`, level: "warning" };
  },

  "articles.updateMeta": (params) => {
    const title = (params.title as string).trim();
    if (title === "") fail("validation", "タイトルを入力してください。", { reason: "empty_title" });
    const tags = parseTags(params.tags as string);
    const newHash = writeFields(params, "before-meta", {
      title: JSON.stringify(title),
      summary: params.summary as string,
      tags: tags.length ? `[${tags.join(", ")}]` : "",
      cover: params.cover as string,
    });
    return { newHash };
  },

  "images.check": (params) => {
    const path = params.path as string;
    return imageReport(imageRefsOf(path, checked(path)));
  },
  "images.checkAll": () => {
    articleCount();
    const report = imageReport(reportArticles().flatMap(([path, file]) => imageRefsOf(path, requireParsed(file))));
    return { text: report.text, level: report.level };
  },
  "images.insert": (params) => {
    const path = params.path as string;
    const file = find(path);
    // サイドカーの `_image_source` / `import_image_for_article` と同じ検査と名前の決め方。
    const source = params.sourceAbsPath as string;
    if (!/^(?:\/|[a-z]:[\\/]|\\\\)/i.test(source) || source.includes("\0")) {
      fail("validation", "画像には絶対パスを指定してください。", { reason: "invalid_image_path" });
    }
    if (source.includes("/missing/")) fail("validation", "画像が見つかりません。", { reason: "image_not_found" });
    const name = source.slice(Math.max(source.lastIndexOf("/"), source.lastIndexOf("\\")) + 1);
    const [stem, suffix] = splitName(name);
    if (!IMAGE_SUFFIXES.includes(suffix.toLowerCase())) {
      fail("validation", "対応していない画像形式です。", { reason: "invalid_image" });
    }
    const assets = `${splitName(ref(path, file).name)[0]}-assets`;
    const [safeStem, safeSuffix] = splitName(safeFilename(name));
    let filename = `${safeStem}${safeSuffix}`;
    for (let index = 2; importedImages.has(resolveRef(path, `${assets}/${filename}`)); index += 1) {
      filename = `${safeStem}-${String(index)}${safeSuffix}`;
    }
    const relativePath = `${assets}/${filename}`;
    importedImages.add(resolveRef(path, relativePath));
    const alt = (params.altText as string).trim() || stem;
    return { markdown: `![${alt}](${relativePath})`, relativePath };
  },
  "images.setCover": (params) => ({ newHash: writeFields(params, "before-cover", { cover: params.relativePath as string }) }),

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
