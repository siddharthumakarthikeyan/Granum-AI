// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { Job, ObjectEntry, TableMetadata } from "../api/types";
import { routeHref, parseRoute } from "../router";
import { useStore } from "../store/store";
import { ComputeForm, ComputePage } from "./ComputePage";
import type { ComputeCatalogue, ComputeManifest, ComputeResult } from "./types";

const manifest: ComputeManifest = {
  protocol: 1, id: "annotation-metrics", title: "Annotation metrics", version: "1.0.0",
  description: "Count objects and inspect box overlap.", entrypoint: "granum_compute_sdk.annotations:run",
  inputs: { annotations: ["bounding_boxes_2d"] },
  parameters: { small_area: { label: "Small object area", kind: "number", default: 1024, minimum: 0, maximum: 1e9, choices: [] } },
  outputs: { object_count: "integer" }, wheels: [],
};
const revision = "a".repeat(64);
const listing = { ...manifest, revision, source: "bundled" };
const source: TableMetadata = {
  url: "/workspace/people/train/v1", name: "v1", project_name: "people", dataset_name: "train",
  description: "", created: "2026-10-26", row_count: 2, parents: [], latest_revision: "/workspace/people/train/v1",
  columns: ["boxes", "other_boxes"].map(name => ({ name, kind: "bounding_boxes_2d", writable: true, default_visible: true, number_role: null })),
};
const entry: ObjectEntry = { ...source, type: "table" };
const running: Job<ComputeResult> = {
  id: "job123", kind: "compute-run", status: "running", phase: "Computing", done: 1, total: 2, elapsed: 3, error: null, result: null, log: ["Reading annotations"],
  context: { plugin: manifest.id, title: manifest.title, project: "people", table: source.url, table_name: "v1" },
};
let catalogue: ComputeCatalogue;
let history: Job<ComputeResult>[];

beforeEach(() => {
  catalogue = { plugins: [listing], installed: [], errors: [], can_manage: true, can_run: true };
  history = [];
  useStore.setState({ licence: null });
  vi.spyOn(api, "computeCatalogue").mockImplementation(async () => structuredClone(catalogue));
  vi.spyOn(api, "computeJobs").mockImplementation(async () => structuredClone(history));
  vi.spyOn(api, "projects").mockResolvedValue([{ name: "people", tables: 1, runs: 0 }]);
  vi.spyOn(api, "tables").mockResolvedValue([entry]);
  vi.spyOn(api, "table").mockResolvedValue(source);
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

function installed() {
  catalogue.installed = [{ id: manifest.id, manifest, revision, source: "bundled", health: "ready" }];
}

it("installs the displayed catalogue revision and shows the job", async () => {
  const install = vi.spyOn(api, "installCompute").mockImplementation(async () => {
    history = [{ ...running, kind: "compute-install", phase: "Installing pinned wheels" }];
    return history[0]!;
  });
  render(<ComputePage />);
  fireEvent.click(await screen.findByRole("button", { name: "Install tool" }));
  await waitFor(() => expect(install).toHaveBeenCalledWith(manifest.id, revision));
  expect(await screen.findByText("Installing pinned wheels")).toBeTruthy();
  expect(screen.getByRole("tab", { name: /Activity/ }).getAttribute("aria-selected")).toBe("true");
});

it("runs on the exact chosen version and opens its immutable result", async () => {
  installed();
  const run = vi.spyOn(api, "runCompute").mockImplementation(async () => {
    history = [{ ...running, status: "done", phase: "Saved dataset version", result: { url: "/workspace/people/train/v2", project: "people", columns: ["metrics_object_count"] } }];
    return history[0]!;
  });
  render(<ComputePage project="people" table={source.url} />);
  const button = await screen.findByRole("button", { name: "Run analysis" });
  await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(false));
  fireEvent.change(screen.getByLabelText("Small object area"), { target: { value: "25" } });
  fireEvent.change(screen.getByLabelText("Output prefix"), { target: { value: "metrics" } });
  fireEvent.click(button);
  await waitFor(() => expect(run).toHaveBeenCalledWith({ plugin: manifest.id, revision, table: source.url, inputs: { annotations: "boxes" }, parameters: { small_area: 25 }, prefix: "metrics" }));
  const link = await screen.findByRole("link", { name: /Open result/ });
  expect(link.getAttribute("href")).toBe(routeHref({ name: "table", project: "people", url: "/workspace/people/train/v2" }));
});

it("blocks incomplete parameters and output collisions before submitting", async () => {
  const onRun = vi.fn();
  vi.mocked(api.table).mockResolvedValue({ ...source, columns: [...source.columns, { name: "annotation_metrics_object_count", kind: "int64", writable: false, default_visible: true, number_role: null }] });
  render(<ComputeForm plugin={manifest} revision={revision} project="people" table={source.url} disabled={false} onRun={onRun} />);
  expect(await screen.findByText(/output columns already exist/)).toBeTruthy();
  const button = screen.getByRole("button", { name: "Run analysis" }) as HTMLButtonElement;
  expect(button.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Output prefix"), { target: { value: "new_metrics" } });
  fireEvent.change(screen.getByLabelText("Small object area"), { target: { value: "" } });
  expect(button.disabled).toBe(true);
  expect(onRun).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("Small object area"), { target: { value: "0" } });
  expect(button.disabled).toBe(false);
});

it("preserves input mappings when catalogue polling returns equivalent objects", async () => {
  const props = { plugin: manifest, revision, project: "people", table: source.url, disabled: false, onRun: vi.fn() };
  const view = render(<ComputeForm {...props} />);
  const input = await screen.findByRole("combobox", { name: "Input annotations" });
  fireEvent.change(input, { target: { value: "other_boxes" } });
  view.rerender(<ComputeForm {...props} plugin={structuredClone(manifest)} />);
  await waitFor(() => expect((screen.getByLabelText("Input annotations") as HTMLSelectElement).value).toBe("other_boxes"));
  expect(api.table).toHaveBeenCalledTimes(1);
});

it("prevents another project's late response from enabling a run", async () => {
  let resolveOld!: (value: TableMetadata) => void;
  vi.mocked(api.table).mockImplementation(() => new Promise(resolve => { resolveOld = resolve; }));
  vi.mocked(api.projects).mockResolvedValue([{ name: "people", tables: 1, runs: 0 }, { name: "other", tables: 0, runs: 0 }]);
  vi.mocked(api.tables).mockImplementation(async project => project === "people" ? [entry] : []);
  render(<ComputeForm plugin={manifest} revision={revision} project="people" table={source.url} disabled={false} onRun={vi.fn()} />);
  await waitFor(() => expect(api.table).toHaveBeenCalled());
  fireEvent.change(screen.getByLabelText("Analysis project"), { target: { value: "other" } });
  resolveOld(source);
  await screen.findByText("This project has no dataset versions yet.");
  expect((screen.getByRole("button", { name: "Run analysis" }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.queryByText("Inspect source version")).toBeNull();
});

it("restores activity after reload and cancels the existing job", async () => {
  installed(); history = [running];
  const cancel = vi.spyOn(api, "cancelJob").mockImplementation(async () => {
    history = [{ ...running, status: "cancelled", error: "Plugin job cancelled" }];
    return history[0]!;
  });
  const first = render(<ComputePage />);
  await screen.findByRole("tab", { name: /Activity/ });
  first.unmount();
  render(<ComputePage />);
  fireEvent.click(await screen.findByRole("tab", { name: /Activity/ }));
  fireEvent.click(await screen.findByRole("button", { name: "Cancel job" }));
  await waitFor(() => expect(cancel).toHaveBeenCalledWith("job123"));
  expect(await screen.findByText("Cancelled")).toBeTruthy();
});

it("enforces reviewer and viewer controls without hiding available tools", async () => {
  installed(); catalogue.can_manage = false; catalogue.can_run = false;
  render(<ComputePage project="people" table={source.url} />);
  const reinstall = await screen.findByRole("button", { name: "Reinstall" });
  expect((reinstall as HTMLButtonElement).disabled).toBe(true);
  expect((screen.getByRole("button", { name: "Run analysis" }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByText(/reviewer or administrator can run/)).toBeTruthy();
});

it("keeps a failed install actionable and displays the actual service error", async () => {
  vi.spyOn(api, "installCompute").mockRejectedValue(new Error("The catalogue changed; refresh before installing"));
  render(<ComputePage />);
  fireEvent.click(await screen.findByRole("button", { name: "Install tool" }));
  expect(await screen.findByRole("alert")).toHaveProperty("textContent", expect.stringContaining("catalogue changed"));
  expect((screen.getByRole("button", { name: "Install tool" }) as HTMLButtonElement).disabled).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await waitFor(() => expect(api.computeCatalogue).toHaveBeenCalledWith(true));
  expect(screen.getByRole("alert").textContent).toContain("catalogue changed");
  fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
  expect(screen.queryByRole("alert")).toBeNull();
});

it("roundtrips project and version links with special characters", () => {
  const route = { name: "compute", project: "People & vehicles", table: "/tmp/data/a?b#c" } as const;
  expect(parseRoute(routeHref(route))).toEqual(route);
});
