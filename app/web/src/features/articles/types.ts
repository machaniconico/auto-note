export type Status = "draft" | "ready" | "scheduled" | "published";
export type StatusFilter = "all" | Status;

export interface ParseError {
  reason: "yaml" | "frontmatter" | "empty_body";
  message: string;
}

export interface ListError {
  /** io は一覧で読めなかった行。読み取り不可とは扱わず、選ぶと get を試す */
  reason: ParseError["reason"] | "encoding" | "too_large" | "unsupported_location" | "io";
  message: string;
}

export interface ListItem {
  path: string;
  name: string;
  mtimeMs: number;
  sizeBytes: number;
  title: string;
  status: Status | null;
  scheduled: string;
  tags: string[];
  summary: string;
  bodyChars: number | null;
  issues: { errors: number; warnings: number } | null;
  error: ListError | null;
}

export interface ListResult {
  items: ListItem[];
  total: number;
  totalAll: number;
}

export interface ArticleRef {
  path: string;
  name: string;
  absPath: string;
  hash: string;
  mtimeMs: number;
  sizeBytes: number;
}

export interface Autosave {
  exists: boolean;
  sizeBytes: number;
  updatedAtMs: number | null;
  newerThanArticle: boolean;
  restorable: boolean;
}

export type ArticleGet = ArticleRef & {
  text: string;
  newline: "lf" | "crlf";
  bom: boolean;
  parseError: ParseError | null;
  autosave: Autosave;
};

export type SaveResult = ArticleRef & { changed: boolean; parseError: ParseError | null };

/** 本文が空など解析できなかったときは、parseError 以外が null になる。 */
export interface PreviewResult {
  title: string | null;
  bodyMarkdown: string | null;
  tags: string[] | null;
  issues: { level: string; message: string }[] | null;
  parseError: ParseError | null;
}

export interface Revision {
  id: string;
  label: string;
  createdAtMs: number;
  sizeBytes: number;
}

export interface HistoryList {
  revisions: Revision[];
  dirAbsPath: string;
}

export const REVISION_LABELS: Record<string, string> = {
  save: "保存",
  "before-restore": "復元前",
  "before-meta": "メタ情報の変更前",
  "before-cover": "カバー変更前",
  "before-image-insert": "画像挿入前",
};

export const STATUS_LABELS: Record<Status, string> = {
  draft: "下書き",
  ready: "公開待ち",
  scheduled: "予約済み",
  published: "公開済み",
};
