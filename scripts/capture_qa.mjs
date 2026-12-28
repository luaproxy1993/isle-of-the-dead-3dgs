#!/usr/bin/env node
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const PROJECT_DIR = "/workspace/isle-of-the-dead-3d-world";
const RENDERS_DIR = path.join(PROJECT_DIR, "renders");
const PORT = 14183;
const CDP_PORT = 19285;

const SHOTS = [
  { file: "01_clay_hero.png",          view: "hero",           mode: "clay"   },
  { file: "02_hero_front.png",         view: "hero",           mode: "hybrid" },
  { file: "03_dock_entrance.png",      view: "dock",           mode: "hybrid" },
  { file: "04_interior_courtyard.png", view: "interior",       mode: "hybrid" },
  { file: "05_back_cliffs_360.png",    view: "back",           mode: "hybrid" },
  { file: "06_aerial_overview.png",    view: "aerial",         mode: "hybrid" },
  { file: "07_pure_3dgs_splats.png",   view: "splats_oblique", mode: "splats" },
];

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitForHttp(url, timeoutMs = 15000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    try { const r = await fetch(url); if (r.ok) return true; } catch {}
    await sleep(200);
  }
  throw new Error("Timed out waiting for " + url);
}

class CDPClient {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.id = 0; this.pending = new Map(); this.events = [];
    this.ready = new Promise((res, rej) => { this.ws.onopen = res; this.ws.onerror = rej; });
    this.ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) reject(new Error(JSON.stringify(msg.error))); else resolve(msg.result);
      } else if (msg.method) this.events.push(msg);
    };
  }
  send(method, params = {}) {
    const id = ++this.id;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  close() { this.ws.close(); }
}

async function main() {
  fs.mkdirSync(RENDERS_DIR, { recursive: true });
  const server = spawn("python3", ["-m", "http.server", String(PORT), "--bind", "127.0.0.1", "--directory", path.join(PROJECT_DIR, "dist")], { cwd: PROJECT_DIR, stdio: "pipe" });
  const chrome = spawn("/usr/bin/google-chrome", [
    "--headless=new", "--no-sandbox", "--disable-gpu-sandbox",
    "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
    "--ignore-gpu-blocklist", "--window-size=1280,720", `--remote-debugging-port=${CDP_PORT}`, "about:blank",
  ], { stdio: "pipe" });

  let cdp = null;
  try {
    await waitForHttp(`http://127.0.0.1:${PORT}/`);
    await waitForHttp(`http://127.0.0.1:${CDP_PORT}/json/list`);
    const targets = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/list`)).json();
    cdp = new CDPClient(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
    await cdp.ready;
    await cdp.send("Page.enable"); await cdp.send("Runtime.enable"); await cdp.send("Log.enable");
    await cdp.send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 720, deviceScaleFactor: 1, mobile: false });
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?demo=1` });

    let ready = false;
    for (let i = 0; i < 160; i++) {
      const res = await cdp.send("Runtime.evaluate", { expression: "Boolean(window.__ISLE_3D__ && window.__ISLE_3D__.ready)", returnByValue: true });
      if (res?.result?.value === true) { ready = true; break; }
      await sleep(300);
    }
    if (!ready) throw new Error("Timed out waiting for __ISLE_3D__.ready");

    const statsRes = await cdp.send("Runtime.evaluate", { expression: "JSON.stringify(window.__ISLE_3D__.getStats())", returnByValue: true });
    console.log("Scene stats:", statsRes?.result?.value);

    for (const shot of SHOTS) {
      await cdp.send("Runtime.evaluate", { expression: `window.__ISLE_3D__.setMode("${shot.mode}"); window.__ISLE_3D__.setView("${shot.view}");` });
      await sleep(350);
      const { data } = await cdp.send("Page.captureScreenshot", { format: "png" });
      fs.writeFileSync(path.join(RENDERS_DIR, shot.file), Buffer.from(data, "base64"));
      console.log("Captured:", shot.file);
    }

    const errors = cdp.events.filter((e) =>
      e.method === "Runtime.exceptionThrown" ||
      (e.method === "Runtime.consoleAPICalled" && e.params?.type === "error") ||
      (e.method === "Log.entryAdded" && e.params?.entry?.level === "error")
    );
    console.log("Console/Page errors:", errors.length);
    if (errors.length > 0) {
      console.error(JSON.stringify(errors, null, 2));
      process.exitCode = 1;
    }
  } finally {
    if (cdp) cdp.close();
    chrome.kill("SIGKILL");
    server.kill("SIGKILL");
  }
}

main().catch((err) => { console.error(err); process.exit(1); });
