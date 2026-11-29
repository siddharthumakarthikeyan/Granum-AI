"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { connectionDetails, sameService, externalLink, downloadAllowed, filename, windowBounds, trustedSender } = require("../src/policy.cjs");

const origin = "http://127.0.0.1:8000";
test("engine connections accept only the local service and absolute workspace paths", () => {
  const value = { url: origin, state_dir: path.resolve("state"), project_root: path.resolve("projects") };
  assert.equal(connectionDetails(value).url, origin);
  for (const url of ["https://untrusted.example", "http://127.0.0.1:8000@untrusted.example", `${origin}/api`, `${origin}?token=1`, "file:///etc/passwd"]) {
    assert.throws(() => connectionDetails({ ...value, url }));
  }
  assert.throws(() => connectionDetails({ ...value, project_root: "relative" }));
});
test("navigation and exports stay on the exact service origin", () => {
  assert.equal(sameService(`${origin}/#/p/orchard`, origin), true);
  for (const target of ["http://127.0.0.1:9000/", "https://127.0.0.1:8000/", "file:///tmp/file", "javascript:alert(1)", `${origin}@untrusted.example/`]) {
    assert.equal(sameService(target, origin), false, target);
    assert.equal(downloadAllowed(target, origin), false, target);
  }
  assert.equal(downloadAllowed(`blob:${origin}/uuid`, origin), true);
  assert.equal(downloadAllowed("blob:https://untrusted.example/uuid", origin), false);
});
test("external links cannot launch arbitrary schemes or lookalike sites", () => {
  assert.equal(externalLink("https://granum.app/docs/course/start"), true);
  for (const target of ["file:///etc/passwd", "ms-settings:privacy", "https://granum.app.untrusted.example", "https://granum.app@untrusted.example", "http://granum.app"]) {
    assert.equal(externalLink(target), false);
  }
});
test("export suggestions cannot choose directories or reserved path syntax", () => {
  assert.equal(filename("../../secrets.json"), "secrets.json");
  assert.equal(filename("C:\\data\\report.json"), "report.json");
  assert.equal(filename(".."), "granum-export");
  assert.equal(filename("invalid:name?"), "invalid_name_");
  assert.equal(filename("CON.json"), "granum-export");
  assert.equal(filename("report. "), "report");
});

test("native actions reject subframes, other windows and untrusted navigation", () => {
  const startupURL = "file:///granum/ui/startup.html";
  const mainFrame = { url: `${origin}/#/projects` };
  const contents = { mainFrame };
  assert.equal(trustedSender({ sender: contents, senderFrame: mainFrame }, contents, startupURL, origin), true);
  assert.equal(trustedSender({ sender: {}, senderFrame: mainFrame }, contents, startupURL, origin), false);
  assert.equal(trustedSender({ sender: contents, senderFrame: { url: mainFrame.url } }, contents, startupURL, origin), false);
  assert.equal(trustedSender({ sender: contents, senderFrame: null }, contents, startupURL, origin), false);
  mainFrame.url = "file:///etc/passwd";
  assert.equal(trustedSender({ sender: contents, senderFrame: mainFrame }, contents, startupURL, origin), false);
  mainFrame.url = startupURL;
  assert.equal(trustedSender({ sender: contents, senderFrame: mainFrame }, contents, startupURL, origin), true);
});
test("restored windows remain visible after a monitor is removed", () => {
  const displays = [{ workArea: { x: 0, y: 0, width: 1366, height: 768 } }];
  for (const saved of [null, {}, { x: -4000, y: -3000, width: 10000, height: 3000 }, { x: NaN, y: 0, width: 400, height: 200 }]) {
    const bounds = windowBounds(saved, displays);
    assert.ok(bounds.x >= 0 && bounds.y >= 0);
    assert.ok(bounds.x + bounds.width <= 1366 && bounds.y + bounds.height <= 768);
  }
});
