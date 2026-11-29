"use strict";
// Exercise main-process behavior with Electron boundaries replaced by test doubles.
// These are lifecycle unit tests, not a real-window or platform qualification.
const test = require("node:test");
const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const vm = require("node:vm");
const { pathToFileURL } = require("node:url");
const policy = require("../src/policy.cjs");

async function harness(t, { single = true, platform = "linux", engineError = null, pythonError = null } = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "granum-desktop-test-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const state = { engineError, pythonError, starts: 0, windows: [], quits: 0, dialogs: [], choice: 0, fetches: [], external: [] };
  const origin = "http://127.0.0.1:9123";
  const app = new EventEmitter();
  Object.assign(app, { setName() {}, setAppUserModelId() {}, enableSandbox() { state.sandbox = true; },
    requestSingleInstanceLock: () => single, quit: () => { state.quits++; }, whenReady: () => Promise.resolve(),
    getPath: () => root, getAppPath: () => root, getVersion: () => "0.1.0", isPackaged: true });
  class Window extends EventEmitter {
    constructor(options) {
      super(); this.options = options; this.loads = []; this.destroyed = false;
      const contents = this.webContents = new EventEmitter();
      Object.assign(contents, { mainFrame: { url: "" }, send() {}, getURL: () => contents.mainFrame.url,
        setWindowOpenHandler: (handler) => { this.openHandler = handler; } });
      state.windows.push(this);
    }
    setMenuBarVisibility() {} isDestroyed() { return this.destroyed; } isMaximized() { return false; }
    getNormalBounds() { return { x: 0, y: 0, width: 1000, height: 700 }; }
    loadFile(file) { return this.loadURL(pathToFileURL(file).href); }
    loadURL(url) { this.loads.push(url); this.webContents.mainFrame.url = url; return Promise.resolve(); }
    setProgressBar(value) { this.progress = value; }
    minimize() { this.minimized = true; } close() { this.emit("close", { preventDefault() {} }); }
  }
  const handlers = new Map();
  const profile = new EventEmitter();
  profile.setPermissionRequestHandler = (handler) => { state.permissionRequest = handler; };
  profile.setPermissionCheckHandler = (handler) => { state.permissionCheck = handler; };
  profile.webRequest = { onHeadersReceived: (handler) => { state.headers = handler; } };
  const electron = { app, BrowserWindow: Window, session: { fromPartition: () => profile },
    screen: { getAllDisplays: () => [{ workArea: { x: 0, y: 0, width: 1280, height: 800 } }] },
    ipcMain: { handle: (name, handler) => handlers.set(name, handler) },
    Menu: { buildFromTemplate: (menu) => menu, setApplicationMenu() {} },
    dialog: { showMessageBoxSync: () => state.choice, showMessageBox: async (_window, options) => state.dialogs.push(options),
      showOpenDialog: async () => ({ canceled: true, filePaths: [] }), showErrorBox: (...args) => state.dialogs.push(args) },
    shell: { openPath: async () => "", openExternal: async (url) => state.external.push(url) },
  };
  const engine = { pythonExecutable: () => { if (state.pythonError) throw state.pythonError; return "/bundled/python"; }, startEngine: async () => {
    state.starts++;
    if (state.engineError) throw state.engineError;
    return { url: origin, state_dir: root, project_root: root };
  } };
  const directory = path.resolve(__dirname, "../src");
  vm.runInNewContext(fs.readFileSync(path.join(directory, "main.cjs"), "utf8"), {
    __dirname: directory, process: { platform, resourcesPath: root, env: {} }, AbortSignal,
    fetch: async (url, options) => { state.fetches.push({ url, options }); return { ok: true }; },
    require: (name) => name === "electron" ? electron : name === "./engine.cjs" ? engine : name === "./policy.cjs" ? policy : require(name),
  });
  await new Promise(setImmediate);
  const window = state.windows[0];
  const invoke = (name, ...args) => handlers.get(name)({ sender: window.webContents, senderFrame: window.webContents.mainFrame }, ...args);
  return { state, window, app, profile, handlers, invoke, origin };
}

test("launch opens a sandboxed native window, keeps navigation local, and denies extra permissions", async (t) => {
  const { state, window, origin } = await harness(t);
  assert.equal(state.sandbox, true);
  assert.equal(window.options.frame, false);
  assert.equal(window.options.webPreferences.sandbox, true);
  assert.equal(window.options.webPreferences.contextIsolation, true);
  assert.equal(window.options.webPreferences.nodeIntegration, false);
  assert.equal(window.webContents.getURL(), origin);
  assert.equal(state.starts, 1);
  let prevented = false;
  window.webContents.emit("will-navigate", { preventDefault: () => { prevented = true; } }, "https://untrusted.example");
  assert.equal(prevented, true);
  assert.equal(window.openHandler({ url: "file:///etc/passwd" }).action, "deny");
  assert.equal(state.external.length, 0);
  assert.equal(state.permissionCheck(), false);
});

test("only the main workspace frame can use native controls or folder selection", async (t) => {
  const { window, handlers, invoke } = await harness(t);
  assert.throws(() => handlers.get("granum:select-directory")({ sender: window.webContents, senderFrame: { url: window.webContents.getURL() } }), /only available/);
  assert.equal(await invoke("granum:select-directory"), null);
  invoke("granum:window", "minimize");
  assert.equal(window.minimized, true);
  assert.throws(() => invoke("granum:window", "arbitrary-command"), /Unknown window action/);
});

test("startup errors stay recoverable and a later reconnect preserves the open workspace", async (t) => {
  const { state, window, invoke, origin } = await harness(t, { engineError: new Error("Engine unavailable") });
  assert.equal(invoke("granum:startup").phase, "failed");
  assert.match(invoke("granum:startup").error, /Engine unavailable/);
  assert.ok(window.webContents.getURL().endsWith("startup.html"));
  state.engineError = null;
  await invoke("granum:retry");
  assert.equal(window.webContents.getURL(), origin);
  const loads = window.loads.length;
  await invoke("granum:retry");
  assert.equal(state.starts, 3);
  assert.equal(window.loads.length, loads);
});

test("exports are not cancelled while unsaved edits can still keep the window open", async (t) => {
  const { state, window, profile, origin } = await harness(t);
  const item = new EventEmitter();
  let cancelled = 0, save;
  Object.assign(item, { getURL: () => `${origin}/api/export`, getFilename: () => "../../results.json",
    setSaveDialogOptions: (options) => { save = options; }, cancel: () => { cancelled++; } });
  profile.emit("will-download", { preventDefault: () => assert.fail("Valid export refused") }, item, window.webContents);
  assert.equal(path.basename(save.defaultPath), "results.json");
  state.choice = 1;
  window.emit("close", { preventDefault: () => assert.fail("Explicit close should reach the unsaved prompt") });
  assert.equal(cancelled, 0);
  state.choice = 0;
  window.webContents.emit("will-prevent-unload", { preventDefault: () => assert.fail("Keep editing must not discard changes") });
  assert.equal(cancelled, 0);
  window.destroyed = true;
  window.emit("closed");
  assert.equal(cancelled, 1);
});

test("a synchronous Python lookup failure does not leave retry permanently locked", async (t) => {
  const { state, invoke, window, origin } = await harness(t, { pythonError: new Error("Python missing") });
  assert.equal(invoke("granum:startup").phase, "failed");
  assert.equal(state.starts, 0);
  state.pythonError = null;
  await invoke("granum:retry");
  assert.equal(state.starts, 1);
  assert.equal(window.webContents.getURL(), origin);
});

test("Windows window close requests idle shutdown without terminating a worker", async (t) => {
  const { app, state, origin } = await harness(t, { platform: "win32" });
  app.emit("window-all-closed");
  await new Promise(setImmediate);
  assert.equal(state.fetches.length, 1);
  assert.equal(state.fetches[0].url, `${origin}/api/service/quit`);
  assert.equal(state.fetches[0].options.method, "POST");
  assert.equal(state.quits, 1);
});

test("a second desktop process does not start another window or engine", async (t) => {
  const { state } = await harness(t, { single: false });
  assert.equal(state.quits, 1);
  assert.equal(state.windows.length, 0);
  assert.equal(state.starts, 0);
});
