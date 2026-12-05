import { isTauri } from "@tauri-apps/api/core";
import { open } from "@tauri-apps/plugin-dialog";
import { useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/features/articles/Dialog";
import { ErrorNotice } from "@/features/articles/ErrorNotice";
import { toRpcError, type RpcError } from "@/rpc/error";

export interface ImageValues {
  sourceAbsPath: string;
  altText: string;
  optimize: boolean;
}

/** サイドカーの `SUPPORTED_IMAGE_SUFFIXES`(images.py)と同じ拡張子。 */
export const IMAGE_EXTENSIONS = ["png", "jpg", "jpeg", "gif", "webp", "svg"];

/**
 * 最適化の初期値。サイドカーの既定(settings.py の `DEFAULT_SETTINGS.image_optimize_by_default`)と同じ。
 * 設定を読む RPC がまだないので、settings.json の値は反映できない。チェックの有無は常に明示して送る。
 */
export const IMAGE_OPTIMIZE_DEFAULT = false;

interface ImageDialogProps {
  optimizeDefault: boolean;
  onSubmit: (values: ImageValues) => Promise<void>;
  onCancel: () => void;
}

export function ImageDialog({ optimizeDefault, onSubmit, onCancel }: ImageDialogProps) {
  const [sourceAbsPath, setSource] = useState("");
  const [altText, setAlt] = useState("");
  const [optimize, setOptimize] = useState(optimizeDefault);
  const [busy, setBusy] = useState(false);
  // 挿入の途中は閉じさせず、二重に送らせない(同じ画像を二度取り込んでしまう)。
  const submitting = useRef(false);
  const [error, setError] = useState<RpcError | null>(null);
  const empty = sourceAbsPath.trim() === "";

  const pick = () => {
    setError(null);
    open({ multiple: false, directory: false, filters: [{ name: "画像", extensions: IMAGE_EXTENSIONS }] })
      .then((picked) => { if (typeof picked === "string") setSource(picked); })
      .catch((cause: unknown) => { setError(toRpcError(cause)); });
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (empty || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError(null);
    onSubmit({ sourceAbsPath: sourceAbsPath.trim(), altText, optimize })
      .catch((cause: unknown) => { setError(toRpcError(cause)); })
      .finally(() => {
        submitting.current = false;
        setBusy(false);
      });
  };

  const cancel = () => { if (!submitting.current) onCancel(); };

  return (
    <Dialog
      title="画像挿入"
      onCancel={cancel}
      actions={
        <>
          <Button variant="ghost" disabled={busy} onClick={cancel}>キャンセル</Button>
          <Button type="submit" form="image-form" disabled={busy || empty}>挿入</Button>
        </>
      }
    >
      <form id="image-form" onSubmit={submit}>
        {isTauri() ? (
          <div className="field">
            <Button variant="ghost" onClick={pick}>ファイルを選択</Button>
            <span aria-label="選んだ画像">{sourceAbsPath || "未選択"}</span>
          </div>
        ) : (
          <label className="field">画像ファイルのパス
            <input type="text" value={sourceAbsPath} onChange={(event) => { setSource(event.target.value); }} />
          </label>
        )}
        <label className="field">代替テキスト
          <input type="text" value={altText} onChange={(event) => { setAlt(event.target.value); }} />
        </label>
        <label>
          <input type="checkbox" checked={optimize} onChange={(event) => { setOptimize(event.target.checked); }} />
          {" "}画像を最適化する
        </label>
      </form>
      {error && <ErrorNotice error={error} />}
    </Dialog>
  );
}
