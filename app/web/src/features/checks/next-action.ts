import { openPath } from "@/lib/opener";
import { rpc } from "@/rpc/client";
import type { NextAction, PublishReadyReport, Report } from "./types";

export interface NextActionContext {
  /** レポートを返す RPC を呼び、結果を画面に出す。 */
  report: (method: string, params: Record<string, unknown>) => Promise<void>;
  editMeta: () => void | Promise<void>;
  mark: () => Promise<void>;
  notice: (text: string) => void;
  /** 操作の対象の記事 */
  path: string;
  /** 取得済みのレポートを画面に出す。 */
  show: (report: Report) => void;
  /** はい / いいえ を尋ねる。 */
  confirm: (title: string, message: string) => Promise<boolean>;
  isCurrent?: () => boolean;
}

/** Tk の `confirm_helper_safety` と同じく、投稿前チェックを通してからヘルパーを開くか決める。 */
async function confirmHelperSafety(ctx: NextActionContext): Promise<boolean> {
  let report: PublishReadyReport;
  try {
    report = await rpc<PublishReadyReport>("publishReady.check", { path: ctx.path, helper: false });
  } catch {
    if (ctx.isCurrent?.() !== false) ctx.notice("投稿前チェックを通せないためヘルパーを開きません");
    return false;
  }
  if (ctx.isCurrent?.() === false) return false;
  if (report.verdict === "READY") return true;
  ctx.show(report);
  if (report.verdict === "BLOCKED") {
    const answer = await ctx.confirm(
      "投稿前NG",
      "投稿前チェックにNGがあります。\n\n"
        + "先に投稿準備パネルの「次を実行」で修正することをおすすめします。\n"
        + "それでも投稿ヘルパーを開きますか？",
    );
    if (!answer) ctx.notice("投稿ヘルパーを開かずに止めました");
    return answer;
  }
  const answer = await ctx.confirm(
    "投稿前確認",
    "投稿前チェックに確認項目があります。\n\n"
      + "内容を確認したうえで投稿ヘルパーを開きますか？",
  );
  if (!answer) ctx.notice("確認項目を見直してください");
  return answer;
}

/** `publishReady.runNext` が返した操作を、id ごとの画面の動作に振り分ける。 */
export async function dispatchNextAction(action: NextAction, ctx: NextActionContext): Promise<void> {
  if (ctx.isCurrent?.() === false) return;
  switch (action.id) {
    case "articles.updateMeta":
      await ctx.editMeta();
      return;
    case "check.article":
    case "review.article":
    case "publishReady.check":
    case "publishReady.generateHelper":
      await ctx.report(action.id, action.params);
      return;
    case "showReport": {
      const { method, path, helper } = action.params;
      if (typeof method !== "string") throw new Error("表示するレポートが返されませんでした");
      if (method === "publishReady.check") await ctx.report(method, { path, helper });
      else if (method === "review.improvementPlan") await ctx.report(method, { path });
      else throw new Error(`未対応のレポートです: ${method}`);
      return;
    }
    case "publishReady.mark":
      await ctx.mark();
      return;
    case "openHelper":
      if (typeof action.params.absPath !== "string") throw new Error("ヘルパーの場所が返されませんでした");
      if (!(await confirmHelperSafety(ctx)) || ctx.isCurrent?.() === false) return;
      await openPath(action.params.absPath);
      ctx.notice("投稿用ヘルパーを開きました");
      return;
    case "focusSchedule":
      ctx.notice("予約日時が未設定です。「予定」画面で予約日時を設定してください。");
      return;
    case "focusStatus":
      ctx.notice("記事の状態を確認してください。状態は記事一覧のバッジで見られます。");
      return;
    default:
      ctx.notice(`未対応の操作です: ${action.id}`);
  }
}
