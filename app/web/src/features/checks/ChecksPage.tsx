import { useRouter } from "@tanstack/react-router";
import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { requestOpenArticle } from "@/features/articles/open-request";
import { ErrorNotice } from "@/features/articles/ErrorNotice";
import { cn } from "@/lib/utils";
import { rpc } from "@/rpc/client";
import { toRpcError, type RpcError } from "@/rpc/error";
import { useConfirm } from "./ConfirmDialog";
import { dispatchNextAction } from "./next-action";
import { ReportView } from "./ReportView";
import type { NextAction, PublishReadyListItem, Report, ReviewAll, ReviewEntry } from "./types";

const CONFLICT_GUIDANCE =
  "記事ファイルが別の場所で書き換えられたため、書き込みませんでした。記事画面で読み込み直してから、もう一度操作してください。";

interface ScopedReport {
  path: string | null;
  result: Report;
}

export function ChecksPage() {
  const router = useRouter({ warn: false }) as { navigate: (options: { to: string }) => Promise<void> } | null;
  const [report, setReport] = useState<ScopedReport | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState<RpcError | null>(null);
  const [pending, setPending] = useState(false);
  const inFlight = useRef(false);
  const [reviews, setReviews] = useState<ReviewEntry[] | null>(null);
  const [publishList, setPublishList] = useState<PublishReadyListItem[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const selectedPath = useRef<string | null>(null);
  const isSelected = (path: string) => path === selectedPath.current;
  const [detail, setDetail] = useState<number | null>(null);
  const [confirm, confirmDialog] = useConfirm(selected);

  const act = (action: () => Promise<void>) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setPending(true);
    setError(null);
    setNotice("");
    void (async () => {
      try {
        await action();
      } catch (cause) {
        const failure = toRpcError(cause);
        if (failure.kind === "conflict") setNotice(CONFLICT_GUIDANCE);
        else setError(failure);
      } finally {
        inFlight.current = false;
        setPending(false);
      }
    })();
  };

  const showResult = (result: Report, path: string | null) => {
    if (path === null || isSelected(path)) setReport({ path, result });
  };
  const show = async (method: string, params: Record<string, unknown> = {}) => {
    const path = typeof params.path === "string" ? params.path : null;
    showResult(await rpc<Report>(method, params), path);
  };
  const refreshReviews = async (showReport: boolean) => {
    const result = await rpc<ReviewAll>("review.all");
    setReviews(result.items);
    setDetail(null);
    if (showReport) showResult(result, null);
  };
  const refreshPublishList = async () => {
    setPublishList((await rpc<{ items: PublishReadyListItem[] }>("publishReady.list")).items);
  };
  const mark = async (path: string) => {
    const article = await rpc<{ hash: string }>("articles.get", { path });
    await show("publishReady.mark", { path, baseHash: article.hash });
    await Promise.all([refreshPublishList(), refreshReviews(false)]);
  };
  const select = (path: string, review: boolean) => {
    selectedPath.current = path;
    setSelected(path);
    setReport((current) => (current?.path && current.path !== path ? null : current));
    setDetail(null);
    if (review) act(() => show("review.article", { path }));
  };

  const visibleReport = report && (report.path === null || report.path === selected) ? report : null;
  const actionPath = visibleReport?.path ?? selected;
  const selectedActionDisabled = pending || actionPath === null;
  const actOnReportArticle = (action: (path: string) => Promise<void>) => {
    if (actionPath !== null && isSelected(actionPath)) act(() => action(actionPath));
  };
  const globalCheck = (label: string, method: string) => (
    <Button variant="ghost" disabled={pending} onClick={() => { act(() => show(method)); }}>{label}</Button>
  );
  const articleCheck = (label: string, method: string) => (
    <Button variant="ghost" disabled={selectedActionDisabled} onClick={() => {
      actOnReportArticle((path) => show(method, { path }));
    }}>{label}</Button>
  );

  const runNext = async (path: string) => {
    const { action } = await rpc<{ action: NextAction }>("publishReady.runNext", { path });
    const isCurrent = () => isSelected(path);
    const noticeIfCurrent = (text: string) => { if (isCurrent()) setNotice(text); };
    await dispatchNextAction(action, {
      report: (method, params) => show(method, params),
      editMeta: () => { noticeIfCurrent("メタ情報は記事画面の「メタ編集」から編集します。「本文を編集」で記事を開けます。"); },
      mark: () => mark(path),
      notice: noticeIfCurrent,
      path,
      show: (result) => { showResult(result, path); },
      confirm,
      isCurrent,
    });
  };

  const openInEditor = () => {
    if (inFlight.current || actionPath === null || !isSelected(actionPath)) return;
    requestOpenArticle(actionPath);
    void router?.navigate({ to: "/articles" });
  };

  const selectedReview = reviews?.find((review) => review.path === selected);
  const detailItem = selectedReview && detail !== null ? selectedReview.items[detail] : undefined;

  return (
    <section className="page" aria-labelledby="page-title">
      <h1 id="page-title">チェック</h1>
      <div className="toolbar" role="group" aria-label="全体のチェック">
        {globalCheck("品質チェック", "quality.run")}
        {globalCheck("全体チェック", "check.all")}
        <Button variant="ghost" disabled={pending} onClick={() => { act(() => refreshReviews(true)); }}>全記事レビュー</Button>
        <Button variant="ghost" disabled={pending} onClick={() => { act(() => refreshReviews(false)); }}>レビュー更新</Button>
        {globalCheck("アクションプラン", "review.actionPlan")}
        {globalCheck("公開キュー", "publishReady.queue")}
        {globalCheck("全画像チェック", "images.checkAll")}
        <Button variant="ghost" disabled={pending} onClick={() => { setReport(null); setNotice(""); setError(null); }}>クリア</Button>
      </div>
      <div className="toolbar" role="group" aria-label="選択した記事の操作">
        {articleCheck("選択記事チェック", "check.article")}
        {articleCheck("選択レビュー", "review.article")}
        {articleCheck("改善プラン", "review.improvementPlan")}
        {articleCheck("投稿準備", "publishReady.check")}
        {articleCheck("HTML確認", "publishReady.generateHelper")}
        <Button variant="ghost" disabled={selectedActionDisabled} onClick={() => { actOnReportArticle(runNext); }}>次を実行</Button>
        <Button variant="ghost" disabled={selectedActionDisabled} onClick={() => { actOnReportArticle(mark); }}>準備OKにする</Button>
        <Button variant="ghost" disabled={selectedActionDisabled} onClick={openInEditor}>本文を編集</Button>
      </div>
      {notice && <p className="notice notice-info" role="status">{notice}</p>}
      {error && <ErrorNotice error={error} />}
      {confirmDialog}
      <div className="checks-grid">
        <div className="checks-lists">
          <section aria-label="レビュー一覧">
            <h2>レビュー一覧</h2>
            {reviews === null && <p className="pane-empty">「レビュー更新」で一覧を読み込みます。</p>}
            {reviews?.length === 0 && <p className="pane-empty">記事レビュー対象がありません。</p>}
            <ul className="article-list">
              {reviews?.map((review) => (
                <li key={review.path}>
                  <button
                    type="button"
                    className={cn("check-row", review.path === selected && "is-current")}
                    aria-current={review.path === selected ? "true" : undefined}
                    disabled={pending}
                    onClick={() => { select(review.path, true); }}
                  >
                    <span className="article-title">{review.title}</span>
                    <span className="article-meta">{review.score}点 {review.ready ? "READY" : review.needsFix ? "要修正" : "確認"}</span>
                  </button>
                </li>
              ))}
            </ul>
            {selectedReview && selectedReview.items.length > 0 && (
              <ul className="article-list" aria-label="レビュー詳細">
                {selectedReview.items.map((item, index) => (
                  <li key={`${item.category}-${String(index)}`}>
                    <button
                      type="button"
                      className={cn("check-row", index === detail && "is-current")}
                      aria-current={index === detail ? "true" : undefined}
                      onClick={() => { setDetail(index); }}
                    >
                      {item.level} {item.category}
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {detailItem && (
              <p className="notice notice-info" role="status">
                {detailItem.message}{detailItem.action && `(対処: ${detailItem.action})`}
              </p>
            )}
          </section>
          <section aria-label="投稿準備一覧">
            <h2>投稿準備一覧</h2>
            <Button variant="ghost" disabled={pending} onClick={() => { act(refreshPublishList); }}>更新</Button>
            {publishList === null && <p className="pane-empty">「更新」で一覧を読み込みます。</p>}
            {publishList?.length === 0 && <p className="pane-empty">記事がありません。</p>}
            <ul className="article-list">
              {publishList?.map((item) => (
                <li key={item.path}>
                  <button
                    type="button"
                    className={cn("check-row", item.path === selected && "is-current")}
                    aria-current={item.path === selected ? "true" : undefined}
                    onClick={() => { select(item.path, false); }}
                  >
                    <span className="article-title">{item.title}</span>
                    <span className="article-meta" data-level={item.level}>{item.verdict}</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        </div>
        <div className="checks-main">
          {visibleReport ? <ReportView report={visibleReport.result} /> : <p className="pane-empty">結果がここに表示されます。</p>}
        </div>
      </div>
    </section>
  );
}
