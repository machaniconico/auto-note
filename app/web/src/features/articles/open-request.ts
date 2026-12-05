/** チェック画面から記事画面へ「この記事を開いて」と頼むための受け渡し。記事画面が開いたときに一度だけ受け取る。 */
let requested: string | null = null;

export function requestOpenArticle(path: string): void {
  requested = path;
}

export function takeOpenRequest(): string | null {
  const path = requested;
  requested = null;
  return path;
}
