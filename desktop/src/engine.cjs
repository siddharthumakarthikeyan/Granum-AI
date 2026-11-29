"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { spawn } = require("node:child_process");
const { connectionDetails } = require("./policy.cjs");

function pythonExecutable({ packaged, resources, appPath, platform = process.platform, override = process.env.GRANUM_PYTHON }) {
  if (override) {
    if (!path.isAbsolute(override) || !fs.existsSync(override)) throw new Error("GRANUM_PYTHON must name an existing absolute Python executable.");
    return override;
  }
  const root = packaged ? path.join(resources, "python") : path.resolve(appPath, "../.venv");
  const python = path.join(root, platform === "win32" ? packaged ? "python.exe" : "Scripts/python.exe" : packaged ? "bin/python3" : "bin/python");
  if (!fs.existsSync(python)) throw new Error(packaged
    ? "The Granum engine is missing from this installation. Reinstall Granum; your projects are stored separately."
    : "The development Python environment is missing. Create .venv and install Granum, or set GRANUM_PYTHON to its executable.");
  return python;
}

function command(python, args, { timeout = 100000, env = process.env, log = () => {}, spawnProcess = spawn } = {}) {
  return new Promise((resolve, reject) => {
    const child = spawnProcess(python, ["-X", "utf8", "-m", "granum", ...args], {
      windowsHide: true, stdio: ["ignore", "pipe", "pipe"],
      env: { ...env, PYTHONUTF8: "1", GRANUM_DESKTOP_ENGINE: "1" },
    });
    let output = "", diagnostic = "", settled = false;
    const finish = (error) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      if (error) reject(error); else resolve(output);
    };
    const timer = setTimeout(() => { child.kill(); finish(new Error("The local engine did not finish starting. Check the service log and retry.")); }, timeout);
    child.stdout.on("data", (chunk) => {
      output += chunk.toString();
      if (output.length > 1024 * 1024) { child.kill(); finish(new Error("The engine returned too much startup output.")); }
    });
    child.stderr.on("data", (chunk) => { diagnostic = (diagnostic + chunk.toString()).slice(-16000); log(chunk.toString()); });
    child.once("error", finish);
    child.once("close", (code) => finish(code === 0 ? null : new Error(diagnostic.trim() || `The local engine exited with code ${code}.`)));
  });
}

async function startEngine(python, options = {}) {
  const { run = command, fetchService = fetch } = options;
  const details = connectionDetails(JSON.parse(await run(python, ["app", "connection"], options)));
  await run(python, ["open", "--no-window"], options);
  const response = await fetchService(`${details.url}/api/health`, { signal: AbortSignal.timeout(5000) });
  if (!response.ok) throw new Error(`The workspace service returned ${response.status}.`);
  const health = await response.json();
  if (typeof health.version !== "string") throw new Error("The service did not identify itself as a Granum workspace.");
  return details;
}

module.exports = { pythonExecutable, command, startEngine };
