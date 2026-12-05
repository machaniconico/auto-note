import { invoke, isTauri } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";
import { mockRpc } from "./mock";

import { toRpcError, type RpcError } from "./error";

export type { RpcError, RpcErrorKind } from "./error";

export type RpcParams = Record<string, unknown>;

export interface Hello {
  protocolVersion: 1;
  appVersion: string;
  pid: number;
  projectDir: string;
}

export interface Notification {
  method: string;
  params: RpcParams;
}

export async function rpc<T>(method: string, params: RpcParams = {}): Promise<T> {
  try {
    if (isTauri()) {
      return await invoke<T>("rpc", { method, params });
    }
    return (await mockRpc(method, params)) as T;
  } catch (error) {
    throw toRpcError(error);
  }
}

export function onNotify(handler: (notification: Notification) => void): Promise<UnlistenFn> {
  if (!isTauri()) return Promise.resolve(() => undefined);
  return listen<Notification>("rpc://notify", ({ payload }) => {
    handler(payload);
  });
}

export function onFatal(handler: (error: RpcError) => void): Promise<UnlistenFn> {
  if (!isTauri()) return Promise.resolve(() => undefined);
  return listen<unknown>("sidecar://fatal", ({ payload }) => {
    handler(toRpcError(payload));
  });
}
