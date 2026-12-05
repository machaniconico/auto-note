import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/features/articles/Dialog";
import { ErrorNotice } from "@/features/articles/ErrorNotice";
import { toRpcError, type RpcError } from "@/rpc/error";

export interface MetaValues {
  title: string;
  summary: string;
  tags: string;
  cover: string;
}

interface MetaDialogProps {
  initial: MetaValues;
  /** エディタに未保存の編集があるか保存中。保存済みの版と食い違うので書き込ませない。 */
  unsaved: boolean;
  onSubmit: (values: MetaValues) => Promise<void>;
  onCancel: () => void;
}

export function MetaDialog({ initial, unsaved, onSubmit, onCancel }: MetaDialogProps) {
  const [values, setValues] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<RpcError | null>(null);
  const emptyTitle = values.title.trim() === "";
  const set = (key: keyof MetaValues) => (event: { target: { value: string } }) => {
    setValues((current) => ({ ...current, [key]: event.target.value }));
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (emptyTitle || unsaved || busy) return;
    setBusy(true);
    setError(null);
    onSubmit({ ...values, title: values.title.trim() })
      .catch((cause: unknown) => { setError(toRpcError(cause)); })
      .finally(() => { setBusy(false); });
  };

  return (
    <Dialog
      title="メタ編集"
      onCancel={onCancel}
      actions={
        <>
          <Button variant="ghost" onClick={onCancel}>キャンセル</Button>
          <Button type="submit" form="meta-form" disabled={busy || emptyTitle || unsaved}>保存</Button>
        </>
      }
    >
      {unsaved && (
        <p role="alert" className="notice notice-warn">
          エディタに未保存の編集があります。先に記事を保存してから、メタ編集を開き直してください。
        </p>
      )}
      <form id="meta-form" onSubmit={submit}>
        <label className="field">タイトル
          <input type="text" value={values.title} onChange={set("title")} />
        </label>
        {emptyTitle && <p role="alert" className="notice notice-warn">タイトルを入力してください。</p>}
        <label className="field">要約
          <textarea rows={3} value={values.summary} onChange={set("summary")} />
        </label>
        <label className="field">タグ(カンマ区切り)
          <input type="text" value={values.tags} onChange={set("tags")} />
        </label>
        <label className="field">カバー画像
          <input type="text" value={values.cover} onChange={set("cover")} />
        </label>
      </form>
      {error && <ErrorNotice error={error} />}
    </Dialog>
  );
}
