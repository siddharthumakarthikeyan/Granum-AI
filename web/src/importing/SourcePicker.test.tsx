// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { DesktopBridge } from "../shell/DesktopTitlebar";
import { useStore } from "../store/store";
import { SourcePicker } from "./SourcePicker";
import { useImport } from "./importStore";

beforeEach(() => {
  useImport.getState().reset();
  useStore.setState({ projects: [], tables: [] });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); delete window.granumDesktop; });
const nativePicker = () => {
  const selectDirectory = vi.fn<DesktopBridge["selectDirectory"]>();
  window.granumDesktop = { platform: "linux", selectDirectory, retry: vi.fn(), minimize: vi.fn(), maximize: vi.fn(), close: vi.fn(), openLogs: vi.fn() };
  return selectDirectory;
};

it("confirms detected splits from the folder chosen in the native picker", async () => {
  const select = nativePicker().mockResolvedValue("/data/orchard");
  const sources = [{ split: "train", annotations: "/data/orchard/train/annotations.json" }];
  const browse = vi.spyOn(api, "browse").mockResolvedValue({ path: "/data/orchard", parent: "/data", entries: [], detected: sources, images: 8 });
  render(<SourcePicker />);
  fireEvent.click(screen.getByRole("button", { name: "Select folder" }));
  await screen.findByRole("dialog");
  await waitFor(() => expect(browse).toHaveBeenCalledWith("/data/orchard"));
  expect(select).toHaveBeenCalledTimes(1);
  expect(useImport.getState().sources).toEqual([]);
  await screen.findByText("1 split found");
  fireEvent.click(screen.getAllByRole("button", { name: "Select folder" }).at(-1)!);
  expect(useImport.getState().sources).toEqual(sources);
});

it("cancelling the native picker preserves the import and does not browse a default folder", async () => {
  const select = nativePicker().mockResolvedValue(null);
  const browse = vi.spyOn(api, "browse");
  render(<SourcePicker />);
  fireEvent.click(screen.getByRole("button", { name: "Select folder" }));
  await waitFor(() => expect(select).toHaveBeenCalledTimes(1));
  await waitFor(() => expect((screen.getByRole("button", { name: "Select folder" }) as HTMLButtonElement).disabled).toBe(false));
  expect(browse).not.toHaveBeenCalled();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(useImport.getState().sources).toEqual([]);
});

it("a failed native picker shows its error and allows another attempt", async () => {
  nativePicker().mockRejectedValue(new Error("The folder picker could not open."));
  render(<SourcePicker />);
  fireEvent.click(screen.getByRole("button", { name: "Select folder" }));
  expect((await screen.findByRole("alert")).textContent).toBe("The folder picker could not open.");
  expect((screen.getByRole("button", { name: "Select folder" }) as HTMLButtonElement).disabled).toBe(false);
});

it("requires an assigned project before starting restricted preflight", () => {
  useImport.setState({ projectName: "outside", sources: [{ split: "train", annotations: "/data/annotations.json", format: "coco" }], tasks: ["object_detection"] });
  render(<SourcePicker allowedProjects={["factory"]} />);
  const submit = screen.getByRole("button", { name: "Create project" }) as HTMLButtonElement;
  expect(submit.disabled).toBe(true);
  expect(screen.getByText("Choose a project assigned to this account.")).toBeTruthy();
  fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: "factory" } });
  expect(submit.disabled).toBe(false);
});

it("explains missing grants and read-only roles", () => {
  render(<SourcePicker allowedProjects={[]} canImport={false} />);
  expect(screen.getByText(/No projects are assigned/)).toBeTruthy();
  expect(screen.getByText(/Import requires the reviewer/)).toBeTruthy();
  expect((screen.getByRole("button", { name: "Create project" }) as HTMLButtonElement).disabled).toBe(true);
});

it("does not offer example creation to accounts without that permission", () => {
  const example = vi.spyOn(api, "exampleDataset");
  render(<SourcePicker canUseExample={false} />);
  const button = screen.getByRole("button", { name: "Use the example dataset" }) as HTMLButtonElement;
  expect(button.disabled).toBe(true);
  fireEvent.click(button);
  expect(example).not.toHaveBeenCalled();
});
