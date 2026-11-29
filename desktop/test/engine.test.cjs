"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { command, startEngine, pythonExecutable } = require("../src/engine.cjs");

function processFixture(onSpawn) {
  const child = new EventEmitter();
  child.stdout = new EventEmitter(); child.stderr = new EventEmitter();
  child.killed = 0; child.kill = () => { child.killed++; };
  return { child, spawnProcess: (...args) => { queueMicrotask(() => onSpawn?.(child, ...args)); return child; } };
}

test("engine commands preserve configuration and use headless Python without shell interpolation", async () => {
  const fixture = processFixture((child, executable, args, options) => {
    assert.equal(executable, "/a path/python");
    assert.deepEqual(args, ["-X", "utf8", "-m", "granum", "open", "--no-window"]);
    assert.equal(options.env.GRANUM_PROJECT_ROOT_URL, "/data/chosen project");
    assert.equal(options.env.GRANUM_DESKTOP_ENGINE, "1");
    assert.equal(options.shell, undefined);
    child.stdout.emit("data", Buffer.from("ready")); child.emit("close", 0);
  });
  assert.equal(await command("/a path/python", ["open", "--no-window"], { ...fixture, env: { GRANUM_PROJECT_ROOT_URL: "/data/chosen project" } }), "ready");
  assert.equal(fixture.child.killed, 0);
});

test("nonzero startup failures keep the engine diagnostic", async () => {
  const fixture = processFixture((child) => { child.stderr.emit("data", Buffer.from("The workspace is not writable")); child.emit("close", 1); });
  await assert.rejects(command("python", [], fixture), /workspace is not writable/);
});

test("an unavailable executable is reported without waiting for a timeout", async () => {
  const fixture = processFixture((child) => child.emit("error", new Error("Executable missing")));
  await assert.rejects(command("python", [], fixture), /Executable missing/);
});

test("startup timeout stops only the launcher process and retains a recovery message", async () => {
  const fixture = processFixture();
  await assert.rejects(command("python", [], { ...fixture, timeout: 1 }), /did not finish starting/);
  assert.equal(fixture.child.killed, 1);
});

test("excessive startup output is bounded", async () => {
  const fixture = processFixture((child) => child.stdout.emit("data", Buffer.alloc(1024 * 1024 + 1, "x")));
  await assert.rejects(command("python", [], fixture), /too much startup output/);
  assert.equal(fixture.child.killed, 1);
});

const details = { url: "http://127.0.0.1:9123", project_root: path.resolve("chosen projects"), state_dir: path.resolve("state") };
test("desktop startup resolves configuration, starts headlessly, and checks service health", async () => {
  const calls = [];
  const run = async (_python, args) => { calls.push(args); return JSON.stringify(details); };
  const fetchService = async (url) => {
    assert.deepEqual(calls, [["app", "connection"], ["open", "--no-window"]]);
    assert.equal(url, `${details.url}/api/health`);
    return { ok: true, json: async () => ({ version: "0.1.0" }) };
  };
  assert.deepEqual(await startEngine("python", { run, fetchService }), details);
});

test("invalid connection data never starts an engine or contacts a remote server", async () => {
  let commands = 0;
  await assert.rejects(startEngine("python", {
    run: async () => { commands++; return JSON.stringify({ ...details, url: "https://untrusted.example" }); },
    fetchService: () => assert.fail("Must not contact the returned remote URL"),
  }), /invalid local service/);
  assert.equal(commands, 1);
});

test("failed and unrelated health responses do not open a workspace", async () => {
  const run = async () => JSON.stringify(details);
  await assert.rejects(startEngine("python", { run, fetchService: async () => ({ ok: false, status: 503 }) }), /503/);
  await assert.rejects(startEngine("python", { run, fetchService: async () => ({ ok: true, json: async () => ({ service: "unrelated" }) }) }), /identify itself/);
});

test("bundled Python is resolved independently of a system Python install", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "granum-engine-test-"));
  try {
    fs.mkdirSync(path.join(root, "python/bin"), { recursive: true });
    const expected = path.join(root, "python/bin/python3");
    fs.writeFileSync(expected, "fixture");
    assert.equal(pythonExecutable({ packaged: true, resources: root, platform: "linux", override: "" }), expected);
    assert.throws(() => pythonExecutable({ packaged: true, resources: root, platform: "win32", override: "" }), /missing from this installation/);
    assert.throws(() => pythonExecutable({ override: "relative/python" }), /existing absolute/);
  } finally { fs.rmSync(root, { recursive: true, force: true }); }
});
