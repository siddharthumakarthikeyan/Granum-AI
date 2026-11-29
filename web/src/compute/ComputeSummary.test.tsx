// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { ComputeSummary } from "./ComputeSummary";

afterEach(cleanup);

it("shows slice evidence, uncertainty and the absence of a comparison without claiming a win", () => {
  render(<ComputeSummary summary={{ kind: "failure-slices", method: "Adjusted Wilson intervals", note: "Validate on fresh held-out data.", slices: [
    { group: "night", samples: 100, errors: 40, error_rate: .4, comparison_samples: 100, comparison_error_rate: .05,
      interval_low: .3, interval_high: .5, comparison_interval_low: .01, comparison_interval_high: .1,
      rate_gap: .35, review_candidate: true, evidence: "40/100 errors compared with 5/100." },
    { group: "uncompared", samples: 1, errors: 1, error_rate: 1, comparison_samples: 0, comparison_error_rate: null,
      interval_low: .2, interval_high: 1, comparison_interval_low: 0, comparison_interval_high: 1,
      rate_gap: 0, review_candidate: false, evidence: "No comparison group." },
  ] }} />);
  expect(screen.getByRole("table").textContent).toContain("+35.0 pp");
  expect(screen.getByText("Review candidate")).toBeTruthy();
  expect(screen.getByText("No comparison")).toBeTruthy();
  expect(screen.getByText("Interval 30.0%–50.0%")).toBeTruthy();
  expect(screen.getByText("40/100 errors compared with 5/100.")).toBeTruthy();
  expect(screen.getByText("Validate on fresh held-out data.")).toBeTruthy();
});

it("keeps an unexpected external summary readable without crashing the report", () => {
  const { container } = render(<ComputeSummary summary={{ kind: "failure-slices", slices: [null, { arbitrary: "data" }] }} />);
  expect(container.querySelector("pre")?.textContent).toContain("arbitrary");
  expect(screen.queryByRole("table")).toBeNull();
});

it("presents ordinary plugin summaries as labelled values", () => {
  render(<ComputeSummary summary={{ images: 1234, overlap_note: "Overlap is a proxy.", available: false }} />);
  expect(screen.getByText("1,234")).toBeTruthy();
  expect(screen.getByText("Overlap note")).toBeTruthy();
  expect(screen.getByText("No")).toBeTruthy();
});

it("explains independent confirmation and abstention for automatic discovery", () => {
  render(<ComputeSummary summary={{ kind: "failure-discovery", discovery_samples: 400, confirmation_samples: 400,
    conditions_searched: 12, selected_candidates: 0, slices: [], omitted: ["Camera search omitted: too many categories."],
    method: "Frozen candidates; adjusted intervals.", note: "Keep a fresh test set." }} />);
  expect(screen.getByText(/separate confirmation partition/)).toBeTruthy();
  expect(screen.getByText(/No review flags were created/)).toBeTruthy();
  expect(screen.getByText(/Camera search omitted/)).toBeTruthy();
  expect(screen.getByRole("table").textContent).toContain("Confirmation error rates");
  expect(screen.getByText("Keep a fresh test set.")).toBeTruthy();
});
