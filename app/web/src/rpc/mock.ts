import type { Hello } from "./client";
import { toRpcError } from "./error";

const hello: Hello = {
  protocolVersion: 1,
  appVersion: "0.1.0-dev",
  pid: 0,
  projectDir: "/mock/auto-note",
};

export function mockRpc(method: string): Promise<unknown> {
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
