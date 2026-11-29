import { expect, test, type APIRequestContext } from "@playwright/test";
import type { Job, ObjectEntry, TableMetadata } from "../src/api/types";
import type { ComputeResult } from "../src/compute/types";
import { routeHref } from "../src/router";

async function finished(request: APIRequestContext, id: string) {
  let job: Job<ComputeResult>;
  await expect.poll(async () => {
    const response = await request.get(`/api/jobs/${id}`);
    expect(response.ok()).toBeTruthy();
    job = await response.json() as Job<ComputeResult>;
    return job.status;
  }, { timeout: 30000 }).not.toBe("running");
  expect(job!.error).toBeNull();
  expect(job!.status).toBe("done");
  return job!.result!;
}

test("compute installs, preserves source rows, restores activity and keeps results after uninstall", async ({ page, request }) => {
  const tables = await (await request.get("/api/projects/qualification/tables")).json() as { tables: ObjectEntry[] };
  const source = tables.tables.find(table => table.dataset_name === "synthetic" && table.name === "train")!;
  expect(source).toBeTruthy();
  const original = await (await request.get("/api/table/rows", { params: { url: source.url, limit: 1 } })).json();
  await page.goto(`/${routeHref({ name: "compute", project: "qualification", table: source.url })}`);
  const installing = page.waitForResponse(response => response.url().endsWith("/api/compute/install") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Install tool", exact: true }).click();
  const install = await installing;
  expect(install.ok()).toBeTruthy();
  await finished(request, (await install.json()).id);
  await page.getByRole("tab", { name: "Tools", exact: true }).click();
  await expect(page.getByRole("button", { name: "Run analysis", exact: true })).toBeEnabled({ timeout: 10000 });
  await page.getByLabel("Output prefix", { exact: true }).fill("metrics");
  const submitting = page.waitForResponse(response => response.url().endsWith("/api/compute/run") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Run analysis", exact: true }).click();
  const submitted = await submitting;
  expect(submitted.ok()).toBeTruthy();
  const result = await finished(request, (await submitted.json()).id);
  expect(result.url).toBeTruthy();
  const metadata = await (await request.get("/api/table", { params: { url: result.url! } })).json() as TableMetadata;
  expect(metadata.parents).toEqual([source.url]);
  expect(metadata.columns.find(column => column.name === "metrics_object_count")?.writable).toBe(false);
  const derived = await (await request.get("/api/table/rows", { params: { url: result.url!, limit: 1 } })).json();
  expect(derived.rows[0].metrics_object_count).toBe(original.rows[0].bbs.instances.length);
  expect(await (await request.get("/api/table/rows", { params: { url: source.url, limit: 1 } })).json()).toEqual(original);

  await page.reload();
  await page.getByRole("tab", { name: /Activity/ }).click();
  const resultLink = page.getByRole("link", { name: /Open result/ });
  await expect(resultLink).toHaveAttribute("href", routeHref({ name: "table", project: "qualification", url: result.url! }));
  await page.getByRole("tab", { name: "Tools", exact: true }).click();
  page.once("dialog", dialog => dialog.accept());
  const uninstalling = page.waitForResponse(response => response.url().endsWith("/api/compute/uninstall") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Uninstall", exact: true }).click();
  const uninstall = await uninstalling;
  expect(uninstall.ok()).toBeTruthy();
  await finished(request, (await uninstall.json()).id);
  expect((await request.get("/api/table", { params: { url: result.url! } })).ok()).toBeTruthy();
});
