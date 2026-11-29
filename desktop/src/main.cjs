"use strict";
const { app, BrowserWindow, dialog, ipcMain, Menu, screen, session, shell } = require("electron");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { pythonExecutable, startEngine } = require("./engine.cjs");
const { sameService, externalLink, downloadAllowed, filename, windowBounds, trustedSender } = require("./policy.cjs");

app.setName("Granum");
app.setAppUserModelId("Granum.Granum");
app.enableSandbox();
const startupFile = path.join(__dirname, "../ui/startup.html");
const startupURL = pathToFileURL(startupFile).href;
let window, connection, starting, stateFile;
let startup = { phase: "starting", message: "Preparing your workspace…", error: "" };
const downloads = new Set();

function log(message) {
  try { fs.appendFileSync(path.join(app.getPath("userData"), "desktop.log"), `${new Date().toISOString()} ${message}\n`); } catch { /* diagnostics cannot hide recovery */ }
}
function setStartup(value) {
  startup = value;
  try { if (window && !window.isDestroyed()) window.webContents.send("granum:startup-state", value); }
  catch (error) { log(`Could not update the display: ${error.message}`); }
}
function trusted(event) {
  return window && trustedSender(event, window.webContents, startupURL, connection?.url);
}
function ipc(name, handler) {
  ipcMain.handle(name, (event, ...args) => {
    if (!trusted(event)) throw new Error("This action is only available in the Granum workspace.");
    return handler(...args);
  });
}
async function connect() {
  if (starting) return starting;
  const showWorkspace = window?.webContents.getURL() === startupURL;
  setStartup({ phase: "starting", message: "Opening your local workspace…", error: "" });
  // Defer even synchronous executable-resolution errors until starting is assigned,
  // so finally can clear it and the recovery button can make a fresh attempt.
  starting = Promise.resolve().then(async () => {
    try {
      const python = pythonExecutable({ packaged: app.isPackaged, resources: process.resourcesPath, appPath: app.getAppPath() });
      const env = { ...process.env, PYTHONNOUSERSITE: "1" };
      delete env.PYTHONHOME;
      if (app.isPackaged && !process.env.GRANUM_PYTHON) { delete env.PYTHONPATH; env.GRANUM_BUNDLED = "1"; }
      connection = await startEngine(python, { log, env });
      if (!window || window.isDestroyed()) return;
      if (showWorkspace) await window.loadURL(connection.url);
      setStartup({ phase: "ready", message: "Workspace ready", error: "" });
    } catch (error) {
      log(error.stack ?? String(error));
      setStartup({ phase: "failed", message: "We couldn't open your workspace.", error: error.message ?? String(error) });
      if (!showWorkspace) throw error;
      if (window && !window.isDestroyed() && window.webContents.getURL() !== startupURL) await window.loadFile(startupFile).catch(log);
    } finally { starting = null; }
  });
  return starting;
}

function installMenu() {
  const back = () => { if (window.webContents.navigationHistory.canGoBack()) window.webContents.navigationHistory.goBack(); };
  const forward = () => { if (window.webContents.navigationHistory.canGoForward()) window.webContents.navigationHistory.goForward(); };
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: "File", submenu: [{ label: "Close window", accelerator: "CmdOrCtrl+W", click: () => window.close() }] },
    { label: "Edit", submenu: [{ role: "undo" }, { role: "redo" }, { type: "separator" }, { role: "cut" }, { role: "copy" }, { role: "paste" }, { role: "selectAll" }] },
    { label: "View", submenu: [{ label: "Back", accelerator: "Alt+Left", click: back }, { label: "Forward", accelerator: "Alt+Right", click: forward },
      { role: "reload" }, { type: "separator" }, { role: "resetZoom" }, { role: "zoomIn" }, { role: "zoomOut" }, { role: "togglefullscreen" }] },
    { label: "Help", submenu: [{ label: "Granum guide", click: () => shell.openExternal("https://granum.app/docs/course/start").catch(log) },
      { label: "Open desktop logs", click: () => shell.openPath(app.getPath("userData")).catch(log) },
      { label: "About Granum", click: () => dialog.showMessageBox(window, { title: "Granum", message: "Granum", detail: `Version ${app.getVersion()}\nYour workspace for data and model development.`, buttons: ["Close"] }) }] },
  ]));
}

function createWindow() {
  let saved;
  try { saved = JSON.parse(fs.readFileSync(stateFile, "utf8")); } catch { /* first launch */ }
  const bounds = windowBounds(saved, screen.getAllDisplays());
  window = new BrowserWindow({ ...bounds, minWidth: Math.min(960, bounds.width), minHeight: Math.min(640, bounds.height),
    title: "Granum", backgroundColor: "#111925", show: false, frame: false,
    icon: path.join(__dirname, "../assets/granum-256.png"),
    webPreferences: { preload: path.join(__dirname, "preload.cjs"), sandbox: true, contextIsolation: true,
      nodeIntegration: false, webSecurity: true, spellcheck: false, partition: "persist:granum" },
  });
  window.setMenuBarVisibility(false);
  window.once("ready-to-show", () => { if (saved?.maximized === true) window.maximize(); window.show(); });
  window.on("close", (event) => {
    if (downloads.size) {
      const choice = dialog.showMessageBoxSync(window, { type: "question", title: "Exports are still saving", message: "Close Granum and cancel unfinished exports?", buttons: ["Keep Granum open", "Close"], defaultId: 0, cancelId: 0 });
      if (choice === 0) { event.preventDefault(); return; }
    }
    try { fs.writeFileSync(`${stateFile}.tmp`, JSON.stringify({ ...window.getNormalBounds(), maximized: window.isMaximized() })); fs.renameSync(`${stateFile}.tmp`, stateFile); } catch (error) { log(error.message); }
  });
  // Cancel only once the window actually closes: a later unsaved-edit prompt can
  // still veto closing, in which case an export must keep running.
  window.on("closed", () => { for (const item of downloads) item.cancel(); });
  window.webContents.on("will-prevent-unload", (event) => {
    const choice = dialog.showMessageBoxSync(window, { type: "question", title: "Unsaved changes", message: "You have unsaved changes in this workspace.", detail: "Keep editing to save your work before leaving.", buttons: ["Keep editing", "Leave workspace"], defaultId: 0, cancelId: 0 });
    if (choice === 1) event.preventDefault();
  });
  window.webContents.on("will-navigate", (event, target) => {
    if (!sameService(target, connection?.url)) event.preventDefault();
  });
  window.webContents.on("will-redirect", (event, target) => { if (!sameService(target, connection?.url)) event.preventDefault(); });
  window.webContents.setWindowOpenHandler(({ url }) => {
    if (externalLink(url)) void shell.openExternal(url).catch(log);
    else if (sameService(url, connection?.url)) void window.loadURL(url).catch(log);
    return { action: "deny" };
  });
  window.webContents.on("render-process-gone", (_event, details) => {
    log(`Renderer stopped: ${details.reason}`);
    setStartup({ phase: "failed", message: "The workspace display stopped unexpectedly.", error: "Reconnect to reopen your saved workspace. Check recovery prompts for any uncommitted edits." });
    void window.loadFile(startupFile).catch(log);
  });
  window.webContents.on("did-fail-load", (_event, code, description, _url, mainFrame) => {
    if (code === -3 || !mainFrame || window.webContents.getURL() === startupURL) return;
    setStartup({ phase: "failed", message: "The workspace could not load.", error: description });
    void window.loadFile(startupFile).catch(log);
  });
  installMenu();
  void window.loadFile(startupFile).then(connect).catch(log);
}

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on("second-instance", () => { if (window && !window.isDestroyed()) { if (window.isMinimized()) window.restore(); window.show(); window.focus(); } });
  app.whenReady().then(() => {
    fs.mkdirSync(app.getPath("userData"), { recursive: true });
    stateFile = path.join(app.getPath("userData"), "window.json");
    const profile = session.fromPartition("persist:granum");
    profile.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
    profile.setPermissionCheckHandler(() => false);
    profile.webRequest.onHeadersReceived((details, callback) => {
      const headers = { ...details.responseHeaders };
      if (sameService(details.url, connection?.url)) {
        // Arrow's builder/valid module compiles validators with Function. Keep its
        // eval allowance inside the sandboxed, Node-free workspace renderer.
        headers["Content-Security-Policy"] = ["default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; frame-src 'none'; base-uri 'self'"];
      }
      callback({ responseHeaders: headers });
    });
    profile.on("will-download", (event, item, contents) => {
      if (contents !== window?.webContents || !downloadAllowed(item.getURL(), connection?.url)) { event.preventDefault(); return; }
      item.setSaveDialogOptions({ title: "Save export", defaultPath: path.join(app.getPath("downloads"), filename(item.getFilename())) });
      downloads.add(item);
      item.on("updated", () => { if (window && !window.isDestroyed()) window.setProgressBar(item.getTotalBytes() > 0 ? item.getReceivedBytes() / item.getTotalBytes() : 2); });
      item.once("done", (_event, result) => {
        downloads.delete(item);
        if (!window || window.isDestroyed()) return;
        window.setProgressBar(-1);
        if (result === "interrupted") void dialog.showMessageBox(window, { type: "error", message: "The export could not finish saving.", detail: "Check free disk space and destination permissions, then export again.", buttons: ["Close"] });
      });
    });
    ipc("granum:window", (action) => {
      if (action === "minimize") window.minimize();
      else if (action === "maximize") window.isMaximized() ? window.unmaximize() : window.maximize();
      else if (action === "close") window.close();
      else throw new Error("Unknown window action");
    });
    ipc("granum:select-directory", async () => {
      const selected = await dialog.showOpenDialog(window, { title: "Choose your dataset folder", properties: ["openDirectory"] });
      return selected.canceled ? null : selected.filePaths[0] ?? null;
    });
    ipc("granum:startup", () => startup);
    ipc("granum:retry", connect);
    ipc("granum:open-logs", () => shell.openPath(app.getPath("userData")));
    createWindow();
  }).catch((error) => { dialog.showErrorBox("Granum could not start", error.message); app.quit(); });
  app.on("window-all-closed", () => {
    // The service owns long-running work. Ask it to exit only when idle; never kill
    // imports, compute or training because somebody closed a desktop window.
    if (process.platform === "win32" && connection) {
      void fetch(`${connection.url}/api/service/quit`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}", signal: AbortSignal.timeout(3000) }).catch((error) => log(error.message)).finally(() => app.quit());
    } else app.quit();
  });
}
