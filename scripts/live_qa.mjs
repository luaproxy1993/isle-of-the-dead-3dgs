#!/usr/bin/env node
// Live QA: open a URL in headless Chrome via CDP, wait for scene ready, record errors, screenshot.
import { spawn } from "node:child_process";
import fs from "node:fs";

const URL_ = process.argv[2];
const OUT = process.argv[3];
const CDP_PORT = 19311;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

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

const profile = fs.mkdtempSync("/tmp/isle-live-qa-");
const chrome = spawn("/usr/bin/google-chrome", [
  "--headless=new", "--no-sandbox", "--disable-gpu-sandbox",
  "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
  "--ignore-gpu-blocklist", "--window-size=1280,720", `--user-data-dir=${profile}`,
  `--remote-debugging-port=${CDP_PORT}`, "about:blank",
], { stdio: "pipe" });

let cdp = null;
try {
  for (let i = 0; i < 75; i++) { try { const r = await fetch(`http://127.0.0.1:${CDP_PORT}/json/list`); if (r.ok) break; } catch {} await sleep(200); }
  const targets = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/list`)).json();
  cdp = new CDPClient(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
  await cdp.ready;
  await cdp.send("Page.enable"); await cdp.send("Runtime.enable"); await cdp.send("Log.enable"); await cdp.send("Network.enable");
  await cdp.send("Network.setCacheDisabled", { cacheDisabled: true });
  await cdp.send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 720, deviceScaleFactor: 1, mobile: false });
  await cdp.send("Page.navigate", { url: URL_ });

  let ready = false;
  for (let i = 0; i < 300; i++) {
    const res = await cdp.send("Runtime.evaluate", { expression: "Boolean(window.__ISLE_3D__ && window.__ISLE_3D__.ready)", returnByValue: true });
    if (res?.result?.value === true) { ready = true; break; }
    await sleep(300);
  }
  console.log("Scene ready:", ready);
  await sleep(2500);
  const statsRes = await cdp.send("Runtime.evaluate", { expression: "JSON.stringify({stats: window.__ISLE_3D__ && window.__ISLE_3D__.getStats(), statsLine: document.getElementById('stats-line')?.textContent, loaderHidden: document.getElementById('loader')?.className, href: location.href})", returnByValue: true });
  console.log("Scene:", statsRes?.result?.value);
  const { data } = await cdp.send("Page.captureScreenshot", { format: "png" });
  fs.writeFileSync(OUT, Buffer.from(data, "base64"));
  console.log("Screenshot:", OUT);

  const errors = cdp.events.filter((e) =>
    e.method === "Runtime.exceptionThrown" ||
    (e.method === "Runtime.consoleAPICalled" && e.params?.type === "error") ||
    (e.method === "Log.entryAdded" && e.params?.entry?.level === "error")
  );
  const responses = cdp.events.filter((e) => e.method === "Network.responseReceived").map((e) => ({ url: e.params.response.url, status: e.params.response.status }));
  const failed = cdp.events.filter((e) => e.method === "Network.loadingFailed").map((e) => ({ id: e.params.requestId, err: e.params.errorText, canceled: e.params.canceled }));
  console.log("Network responses:");
  for (const r of responses) console.log(" ", r.status, r.url);
  const bad = responses.filter((r) => r.status >= 400);
  console.log("HTTP >=400:", bad.length, JSON.stringify(bad));
  console.log("Loading failed:", failed.length, JSON.stringify(failed));
  console.log("Console/Page errors:", errors.length);
  if (errors.length) console.log(JSON.stringify(errors, null, 2));
  if (!ready || errors.length || bad.length) process.exitCode = 1;
} finally {
  if (cdp) cdp.close();
  chrome.kill("SIGKILL");
}
