"use strict";
const { contextBridge, ipcRenderer } = require("electron");
contextBridge.exposeInMainWorld("granumDesktop", Object.freeze({
  platform: process.platform,
  minimize: () => ipcRenderer.invoke("granum:window", "minimize"),
  maximize: () => ipcRenderer.invoke("granum:window", "maximize"),
  close: () => ipcRenderer.invoke("granum:window", "close"),
  selectDirectory: () => ipcRenderer.invoke("granum:select-directory"),
  retry: () => ipcRenderer.invoke("granum:retry"),
  startup: () => ipcRenderer.invoke("granum:startup"),
  openLogs: () => ipcRenderer.invoke("granum:open-logs"),
  onStartup: (callback) => {
    const listener = (_event, value) => callback(value);
    ipcRenderer.on("granum:startup-state", listener);
    return () => ipcRenderer.removeListener("granum:startup-state", listener);
  },
}));
