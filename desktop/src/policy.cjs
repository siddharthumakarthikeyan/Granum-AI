"use strict";

const path = require("node:path");

function connectionDetails(value) {
  if (!value || typeof value.url !== "string") throw new Error("The local engine did not return a service address.");
  const url = new URL(value.url);
  if (url.protocol !== "http:" || url.hostname !== "127.0.0.1" || url.username || url.password ||
      url.pathname !== "/" || url.search || url.hash) throw new Error("The engine returned an invalid local service address.");
  if (!path.isAbsolute(value.state_dir ?? "") || !path.isAbsolute(value.project_root ?? "")) {
    throw new Error("The engine returned invalid workspace paths.");
  }
  return { url: url.origin, state_dir: value.state_dir, project_root: value.project_root };
}

function sameService(target, origin) {
  try {
    const url = new URL(target);
    return Boolean(origin) && url.origin === origin && !url.username && !url.password && url.protocol === "http:";
  } catch { return false; }
}

function externalLink(target) {
  try {
    const url = new URL(target);
    return url.protocol === "https:" && !url.username && !url.password &&
      ["granum.app", "www.granum.app", "docs.granum.app"].includes(url.hostname);
  } catch { return false; }
}

function downloadAllowed(target, origin) {
  return sameService(target.startsWith("blob:") ? target.slice(5) : target, origin);
}

function filename(value) {
  const name = String(value).replace(/\\/g, "/").split("/").pop().replace(/[<>:"|?*\x00-\x1f]/g, "_").slice(0, 180).replace(/[. ]+$/, "");
  return name && !/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)/i.test(name) ? name : "granum-export";
}

function trustedSender(event, contents, startupURL, origin) {
  return Boolean(event.senderFrame && event.sender === contents && event.senderFrame === contents.mainFrame &&
    (event.senderFrame.url === startupURL || sameService(event.senderFrame.url, origin)));
}

function windowBounds(saved, displays) {
  const primary = displays[0]?.workArea ?? { x: 0, y: 0, width: 1440, height: 900 };
  const valid = saved && [saved.x, saved.y, saved.width, saved.height].every(Number.isFinite);
  const area = valid && displays.find(({ workArea: a }) => saved.x >= a.x && saved.y >= a.y &&
    saved.x + 100 <= a.x + a.width && saved.y + 100 <= a.y + a.height)?.workArea || primary;
  const width = Math.round(Math.min(area.width, Math.max(960, valid ? saved.width : 1440)));
  const height = Math.round(Math.min(area.height, Math.max(640, valid ? saved.height : 940)));
  return { width, height, x: Math.round(Math.max(area.x, Math.min(valid ? saved.x : area.x + (area.width - width) / 2, area.x + area.width - width))),
    y: Math.round(Math.max(area.y, Math.min(valid ? saved.y : area.y + (area.height - height) / 2, area.y + area.height - height))) };
}

module.exports = { connectionDetails, sameService, externalLink, downloadAllowed, filename, windowBounds, trustedSender };
