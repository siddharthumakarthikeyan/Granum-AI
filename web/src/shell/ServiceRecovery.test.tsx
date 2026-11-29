// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ServiceRecovery } from "./ServiceRecovery";

afterEach(() => { cleanup(); delete window.granumDesktop; });
it("reconnects without requiring a terminal and prevents duplicate requests", async () => {
  let finish!: () => void;
  const retry = vi.fn(() => new Promise<void>((resolve) => { finish = resolve; }));
  render(<ServiceRecovery error="Service unavailable" retry={retry} />);
  fireEvent.click(screen.getByRole("button", { name: "Reconnect to workspace" }));
  const pending = screen.getByRole("button", { name: "Reconnecting…" }) as HTMLButtonElement;
  expect(pending.disabled).toBe(true);
  fireEvent.click(pending);
  expect(retry).toHaveBeenCalledTimes(1);
  finish();
  await waitFor(() => expect((screen.getByRole("button", { name: "Reconnect to workspace" }) as HTMLButtonElement).disabled).toBe(false));
});

it("retains an actionable error and optional headless instructions after a failed retry", async () => {
  const retry = vi.fn().mockRejectedValue(new Error("Connection refused"));
  render(<ServiceRecovery error="Service unavailable" retry={retry} />);
  fireEvent.click(screen.getByRole("button", { name: "Reconnect to workspace" }));
  await waitFor(() => expect(screen.getByText("Connection refused")).toBeTruthy());
  expect(screen.getByText("granum open --no-window")).toBeTruthy();
  expect((screen.getByRole("button", { name: "Reconnect to workspace" }) as HTMLButtonElement).disabled).toBe(false);
});

it("restarts the native engine before reconnecting and preserves a failed startup diagnostic", async () => {
  const restart = vi.fn().mockRejectedValueOnce(new Error("The engine is unavailable")).mockResolvedValue(undefined);
  window.granumDesktop = { platform: "linux", retry: restart, selectDirectory: vi.fn(), minimize: vi.fn(), maximize: vi.fn(), close: vi.fn(), openLogs: vi.fn() };
  const retry = vi.fn().mockResolvedValue(undefined);
  render(<ServiceRecovery error="Service unavailable" retry={retry} />);
  fireEvent.click(screen.getByRole("button", { name: "Reconnect to workspace" }));
  await screen.findByText("The engine is unavailable");
  expect(retry).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Reconnect to workspace" }));
  await waitFor(() => expect(retry).toHaveBeenCalledTimes(1));
  expect(restart).toHaveBeenCalledTimes(2);
});
