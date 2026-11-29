// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it } from "vitest";
import type { ProjectCard } from "../api/types";
import { routeHref } from "../router";
import { rememberProject } from "../shell/preferences";
import { WorkspaceLaunchpad } from "./WorkspaceLaunchpad";

const card: ProjectCard = { name: "orchard", tasks: ["object_detection"], datasets: 1, sets: ["train"], images: 12,
  verified: 4, boxes: 24, classes: 2, versions: 1, runs: 0, last_run: null, updated: "2026-10-26", covers: [] };
beforeEach(() => localStorage.clear());
afterEach(cleanup);

it("resumes the last opened project and explains the actual review count", () => {
  rememberProject("orchard");
  render(<WorkspaceLaunchpad cards={[{ ...card, name: "newer", updated: "2026-10-27" }, card]} />);
  expect(screen.getByRole("heading", { name: "orchard" })).toBeTruthy();
  expect(screen.getByText(/8 images still unverified/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Continue review" }).getAttribute("href"))
    .toBe(routeHref({ name: "images", project: "orchard", review: true }));
});

it("ignores deleted recent projects and selects a real project", () => {
  rememberProject("deleted");
  render(<WorkspaceLaunchpad cards={[card, { ...card, name: "latest", updated: "2026-10-27", images: 0 }]} />);
  expect(screen.getByRole("heading", { name: "latest" })).toBeTruthy();
  expect(screen.getByRole("link", { name: "Import data" }).getAttribute("href"))
    .toBe(routeHref({ name: "import", project: "latest" }));
});

it("asks for approval and split checks before suggesting a first training baseline", () => {
  render(<WorkspaceLaunchpad cards={[{ ...card, verified: 12 }]} />);
  expect(screen.getByText(/Check dataset approval and evaluation splits/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Explore training" }).getAttribute("href"))
    .toBe(routeHref({ name: "runs", project: card.name }));
});

it("opens recorded findings after review and training without claiming a quality result", () => {
  render(<WorkspaceLaunchpad cards={[{ ...card, verified: 12, runs: 1 }]} />);
  expect(screen.getByRole("link", { name: "Explore findings" }).getAttribute("href"))
    .toBe(routeHref({ name: "findings", project: card.name }));
  expect(screen.getByText(/Use recorded predictions/)).toBeTruthy();
});

it("does not invent projects or recommendations when summaries are absent", () => {
  const { container } = render(<WorkspaceLaunchpad cards={[]} />);
  expect(container.childElementCount).toBe(0);
});
