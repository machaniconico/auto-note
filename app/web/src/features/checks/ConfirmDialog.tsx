import { useCallback, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/features/articles/Dialog";

interface Question {
  owner: object;
  title: string;
  message: string;
  resolve: (answer: boolean) => void;
}

/** はい / いいえ の確認(Tk の askyesno)。`confirm` は答えで解決する。閉じたら「いいえ」。 */
export function useConfirm(scope: string | null): [(title: string, message: string) => Promise<boolean>, ReactNode] {
  const owner = useMemo(() => ({ scope }), [scope]);
  const activeOwner = useRef<object | null>(null);
  const pending = useRef<Question | null>(null);
  const [question, setQuestion] = useState<Question | null>(null);
  const answer = useCallback((current: Question, value: boolean) => {
    if (pending.current !== current) return;
    pending.current = null;
    setQuestion(null);
    current.resolve(value);
  }, []);

  useLayoutEffect(() => {
    activeOwner.current = owner;
    return () => {
      activeOwner.current = null;
      const current = pending.current;
      if (current?.owner === owner) answer(current, false);
    };
  }, [owner, answer]);

  const confirm = (title: string, message: string) => {
    if (activeOwner.current !== owner || pending.current) return Promise.resolve(false);
    return new Promise<boolean>((resolve) => {
      const current = { owner, title, message, resolve };
      pending.current = current;
      setQuestion(current);
    });
  };
  const element = question?.owner === owner && (
    <Dialog
      title={question.title}
      onCancel={() => { answer(question, false); }}
      actions={
        <>
          <Button variant="ghost" onClick={() => { answer(question, false); }}>いいえ</Button>
          <Button onClick={() => { answer(question, true); }}>はい</Button>
        </>
      }
    >
      <p className="confirm-message">{question.message}</p>
    </Dialog>
  );
  return [confirm, element];
}
