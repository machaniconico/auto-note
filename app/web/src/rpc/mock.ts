import type { Hello } from "./client";
import { toRpcError } from "./error";

const hello: Hello = {
  protocolVersion: 1,
  appVersion: "0.1.0-dev",
  pid: 0,
  projectDir: "/mock/auto-note",
};

// params は偽サイドカーを拡張するときのために受け取る(現状の method は params を使わない)。
// eslint-disable-next-line @typescript-eslint/no-unused-vars
export function mockRpc(method: string, _params: Record<string, unknown> = {}): Promise<unknown> {
  if (method === "system.status") {
    return Promise.resolve({ ...hello });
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
