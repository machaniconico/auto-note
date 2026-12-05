const errorKinds = [
  "parse",
  "validation",
  "not_found",
  "conflict",
  "article_parse",
  "io",
  "browser_login_required",
  "browser_selector",
  "browser_timeout",
  "cancelled",
  "sidecar_restarted",
  "internal",
] as const;

export type RpcErrorKind = (typeof errorKinds)[number];

export type RpcError = Error & {
  [Kind in RpcErrorKind]: {
    kind: Kind;
    message: string;
    hint: string | null;
    retryable: boolean;
    traceId: string;
    details: Record<string, unknown> | null;
  };
}[RpcErrorKind];

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function traceId(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}

export function toRpcError(value: unknown): RpcError {
  const data = isRecord(value) ? value : {};
  const kind = errorKinds.find((kind) => kind === data.kind) ?? "internal";

  const message = typeof data.message === "string" ? data.message : "通信に失敗しました";

  return Object.assign(new Error(message), {
    name: "RpcError",
    kind,
    hint: typeof data.hint === "string" ? data.hint : null,
    retryable: data.retryable === true,
    traceId:
      typeof data.traceId === "string" && /^[0-9a-f]{32}$/i.test(data.traceId)
        ? data.traceId
        : traceId(),
    details: isRecord(data.details) ? data.details : null,
  });
}
