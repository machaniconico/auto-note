import { invoke, isTauri } from "@tauri-apps/api/core";
import { beforeEach, expect, test, vi } from "vitest";
import { rpc, type Hello } from "./client";

vi.mock("@tauri-apps/api/core", () => ({
  invoke: vi.fn(),
  isTauri: vi.fn(),
}));

const errorPayload = {
  message: "記事が見つかりません",
  hint: "記事一覧を確認してください",
  retryable: false,
  traceId: "1234567890abcdef1234567890abcdef",
  details: { articleId: "demo" },
};

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(isTauri).mockReturnValue(true);
});

test("client_maps_error_kind", async () => {
  const error = { kind: "not_found", ...errorPayload };
  vi.mocked(invoke).mockRejectedValue(error);

  await expect(rpc("article.get", { id: "demo" })).rejects.toMatchObject(error);
  expect(invoke).toHaveBeenCalledWith("rpc", { method: "article.get", params: { id: "demo" } });
});

test("client_unknown_kind_falls_back_to_internal", async () => {
  vi.mocked(invoke).mockRejectedValue({ kind: "unrecognized", ...errorPayload });

  await expect(rpc("system.status")).rejects.toMatchObject({ kind: "internal", ...errorPayload });
});

test("mock_transport_used_outside_tauri", async () => {
  vi.mocked(isTauri).mockReturnValue(false);

  const hello = await rpc<Hello>("system.status");
  expect(hello.protocolVersion).toBe(1);
  expect(hello.appVersion).toBe("0.1.0-dev");
  expect(invoke).not.toHaveBeenCalled();
});
