export type Level = "success" | "info" | "warning" | "error";
export type Tone = "success" | "info" | "warn" | "error";

/** サイドカーの level を通知の色(notice-<tone>)に対応させる。 */
export const LEVEL_TONES: Record<Level, Tone> = {
  success: "success",
  info: "info",
  warning: "warn",
  error: "error",
};

export interface Report {
  text: string;
  level: Level;
}

export interface PublishReadyItem {
  name: string;
  status: string;
  label: string;
  next: string;
}

export type PublishReadyReport = Report & {
  verdict: string;
  items: PublishReadyItem[];
  helperAbsPath?: string;
};

export interface ReviewItem {
  category: string;
  level: string;
  message: string;
  action: string;
  penalty: number;
}

export interface ReviewEntry {
  path: string;
  title: string;
  status: string;
  score: number;
  ready: boolean;
  needsFix: boolean;
  items: ReviewItem[];
}

export type ReviewAll = Report & { items: ReviewEntry[] };

export interface PublishReadyListItem {
  path: string;
  title: string;
  verdict: string;
  level: Level;
}

export interface NextAction {
  id: string;
  params: Record<string, unknown>;
}
