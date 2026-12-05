import { emit } from "@tauri-apps/api/event";
import { clearMocks, mockIPC } from "@tauri-apps/api/mocks";
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "@/app";
import { useConnection } from "@/connection";

beforeEach(() => {
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
});

afterEach(async () => {
  await act(() => {
    cleanup();
    return Promise.resolve();
  });
  clearMocks();
  useConnection.setState({ status: "connecting", fatal: null });
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

test("status_bar_shows_version", async () => {
  render(<App />);

  expect(await screen.findByText("バージョン 0.1.0-dev")).toBeTruthy();
  expect(await screen.findByText("接続済み", { selector: '[role="status"]' })).toBeTruthy();
});

test("fatal_sidecar_event_shows_banner_and_disconnected_state", async () => {
  vi.stubGlobal("isTauri", true);
  mockIPC((command, args) => {
    expect(command).toBe("rpc");
    expect(args).toEqual({ method: "system.status", params: {} });
    return { protocolVersion: 1, appVersion: "2.0-test", pid: 123, projectDir: "/test" };
  }, { shouldMockEvents: true });
  render(<App />);

  expect(await screen.findByText("バージョン 2.0-test")).toBeTruthy();
  await act(() =>
    emit("sidecar://fatal", {
      kind: "internal",
      message: "サイドカーを起動できませんでした",
      retryable: false,
    }),
  );
  expect(screen.getByRole("alert").textContent).toBe("サイドカーを起動できませんでした");
  expect(screen.getByRole("status").textContent).toBe("切断");
});
