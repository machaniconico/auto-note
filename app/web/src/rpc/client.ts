/// <reference types="vite/client" />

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

const e2eBridge = import.meta.env.VITE_E2E_BRIDGE as string | undefined;

export async function rpc<T>(method: string, params: RpcParams = {}): Promise<T> {
  try {
    if (import.meta.env.DEV && e2eBridge) {
      const { request } = await import("./e2e-transport");
      return (await request(e2eBridge, method, params)) as T;
    }
    if (isTauri()) {
      return await invoke<T>("rpc", { method, params });
    }
    return (await mockRpc(method, params)) as T;
  } catch (error) {
    throw toRpcError(error);
  }
}

export function onNotify(handler: (notification: Notification) => void): Promise<UnlistenFn> {
  if (import.meta.env.DEV && e2eBridge) {
    return import("./e2e-transport").then(({ subscribe }) => subscribe(e2eBridge, handler));
  }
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
