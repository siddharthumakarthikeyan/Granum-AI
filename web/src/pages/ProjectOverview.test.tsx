// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { ObjectEntry } from "../api/types";
import { useStore } from "../store/store";
import { ProjectOverview } from "./ProjectOverview";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("shows the latest recorded metric without ranking incompatible evaluation populations", () => {
  vi.spyOn(api, "trainingStatus").mockRejectedValue(new Error("No active job"));
  const older: ObjectEntry = { name: "small-validation", url: "/old", type: "run", project_name: "orchard",
    dataset_name: "", created: "2026-10-25", row_count: 12, parents: [], description: "", status: "completed",
    last_metrics: { accuracy: 0.99 }, inputs: ["/small-validation"] };
  const latest = { ...older, name: "held-out-evaluation", url: "/new", created: "2026-10-26", row_count: 1200,
    last_metrics: { accuracy: 0.71 }, inputs: ["/independent-test"] };
  useStore.setState({ loadedProject: "orchard", project: "orchard", tables: [], runs: [older, latest], imports: [], loading: false });
  render(<ProjectOverview project="orchard" />);
  const metric = screen.getByText("Latest Accuracy").closest(".dashboard-metric") as HTMLElement;
  expect(within(metric).getByText("0.710")).toBeTruthy();
  expect(within(metric).getByText("held-out-evaluation")).toBeTruthy();
  const rows = screen.getAllByRole("row");
  expect(within(rows[1]!).getByRole("link", { name: "held-out-evaluation" })).toBeTruthy();
  expect(screen.queryByText(/Best Accuracy|ranked by/)).toBeNull();
});
