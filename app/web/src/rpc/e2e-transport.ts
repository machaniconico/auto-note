import type { Notification, RpcParams } from "./client";
import { toRpcError } from "./error";

type Reply =
  | { id: number; result: unknown }
  | { id: number; error: { data?: unknown; message: string } };

interface Pending {
  resolve: (value: unknown) => void;
  reject: (reason: unknown) => void;
}

const stopped = toRpcError({
  kind: "sidecar_restarted",
  message: "E2E bridge disconnected",
  retryable: true,
});
const listeners = new Set<(notification: Notification) => void>();
let connection: ReturnType<typeof connect> | undefined;
let nextId = 0;

function connect(url: string) {
  const socket = new WebSocket(url);
  const pending = new Map<number, Pending>();
  const opened = new Promise<void>((resolve, reject) => {
    socket.addEventListener("open", () => { resolve(); }, { once: true });
    socket.addEventListener("close", () => { reject(stopped); }, { once: true });
  });

  socket.addEventListener("message", (event: MessageEvent<string>) => {
    const message = JSON.parse(event.data) as Notification | Reply;
    if ("id" in message) {
      const request = pending.get(message.id);
      if (!request) return;
      pending.delete(message.id);
      if ("error" in message) request.reject(toRpcError(message.error.data ?? message.error));
      else request.resolve(message.result);
    } else {
      for (const handler of listeners) handler({ method: message.method, params: message.params });
    }
  });

  socket.addEventListener("close", () => {
    connection = undefined;
    for (const request of pending.values()) request.reject(stopped);
    pending.clear();
  });

  return { socket, opened, pending };
}

export async function request(url: string, method: string, params: RpcParams): Promise<unknown> {
  const { socket, opened, pending } = connection ??= connect(url);
  await opened;
  if (socket.readyState !== WebSocket.OPEN) throw stopped;

  const id = ++nextId;
  const message = JSON.stringify({ jsonrpc: "2.0", id, method, params });
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    try {
      socket.send(message);
    } catch (error) {
      pending.delete(id);
      reject(toRpcError(error));
    }
  });
}

export async function subscribe(url: string, handler: (notification: Notification) => void) {
  const { opened } = connection ??= connect(url);
  listeners.add(handler);
  try {
    await opened;
  } catch (error) {
    listeners.delete(handler);
    throw error;
  }
  return () => { listeners.delete(handler); };
}
