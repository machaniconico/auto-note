import ReactMarkdown from "react-markdown";
import rehypeSanitize from "rehype-sanitize";
import remarkGfm from "remark-gfm";
import { openExternal } from "@/lib/opener";
import type { PreviewResult } from "./types";

/** 生 HTML は捨て、サニタイズし、画像(外部読み込み)は出さない。リンクは外部ブラウザで開く。 */
export function Preview({ preview }: { preview: PreviewResult | null }) {
  return (
    <section className="pane preview-pane" aria-label="プレビュー">
      {preview ? (
        <article className="prose">
          {preview.title && <h1>{preview.title}</h1>}
          {preview.parseError && preview.bodyMarkdown === null && (
            <p className="pane-empty">プレビューを表示できません({preview.parseError.message})</p>
          )}
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            rehypePlugins={[rehypeSanitize]}
            skipHtml
            disallowedElements={["img"]}
            components={{
              a: ({ href, children }) => (
                <a
                  href={href}
                  onClick={(event) => {
                    event.preventDefault();
                    if (href && /^https?:\/\//i.test(href)) void openExternal(href);
                  }}
                >
                  {children}
                </a>
              ),
            }}
          >
            {preview.bodyMarkdown ?? ""}
          </ReactMarkdown>
          {preview.issues && preview.issues.length > 0 && (
            <ul className="preview-issues" aria-label="確認事項">
              {preview.issues.map((issue, index) => (
                <li key={index} data-level={issue.level}>{issue.message}</li>
              ))}
            </ul>
          )}
        </article>
      ) : (
        <p className="pane-empty">記事を開くとプレビューが表示されます</p>
      )}
    </section>
  );
}
