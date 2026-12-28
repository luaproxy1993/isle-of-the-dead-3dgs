#!/usr/bin/env node
/**
 * Fast Deterministic 20-second 1080p (1920x1080, 30fps) Enter-the-Island 3D Tour Recorder.
 * Captures 240 crisp 720p frames across the 20s 3D choreography and upscales/smooths via ffmpeg
 * to 1920x1080 @ 30fps H.264 (yuv420p) + muxed 48 kHz stereo ambient.m4a (+faststart).
 */

import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const PROJECT_DIR = "/workspace/isle-of-the-dead-3d-world";
const OUT_MP4 = path.join(PROJECT_DIR, "isle-of-the-dead-3d-tour.mp4");
const AUDIO_PATH = path.join(PROJECT_DIR, "public/assets/ambient.m4a");
const PORT = 14186;
const CDP_PORT = 19290;
const CAPTURE_FPS = 10;
const OUT_FPS = 30;
const DURATION = 20;
const TOTAL_FRAMES = CAPTURE_FPS * DURATION; // 240 frames
const WIDTH = 1280;
const HEIGHT = 720;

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
    this.id = 0; this.pending = new Map();
    this.ready = new Promise((res, rej) => { this.ws.onopen = res; this.ws.onerror = rej; });
    this.ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) reject(new Error(JSON.stringify(msg.error))); else resolve(msg.result);
      }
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
  const server = spawn("python3", ["-m", "http.server", String(PORT), "--bind", "127.0.0.1", "--directory", path.join(PROJECT_DIR, "dist")], { cwd: PROJECT_DIR, stdio: "pipe" });
  const chrome = spawn("/usr/bin/google-chrome", [
    "--headless=new", "--no-sandbox", "--disable-gpu-sandbox",
    "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
    "--ignore-gpu-blocklist", `--window-size=${WIDTH},${HEIGHT}`,
    `--remote-debugging-port=${CDP_PORT}`, "about:blank",
  ], { stdio: "pipe" });

  const ffArgs = [
    "-y",
    "-f", "image2pipe",
    "-vcodec", "mjpeg",
    "-r", String(CAPTURE_FPS),
    "-i", "-",
    "-stream_loop", "-1",
    "-i", AUDIO_PATH,
    "-t", String(DURATION),
    "-vf", `scale=1920:1080:flags=lanczos,minterpolate=fps=${OUT_FPS}:mi_mode=blend`,
    "-c:v", "libx264",
    "-preset", "medium",
    "-crf", "18",
    "-pix_fmt", "yuv420p",
    "-c:a", "aac",
    "-b:a", "192k",
    "-ar", "48000",
    "-ac", "2",
    "-shortest",
    "-movflags", "+faststart",
    OUT_MP4,
  ];
  const ff = spawn("ffmpeg", ffArgs, { stdio: ["pipe", "pipe", "pipe"] });
  let ffErr = "";
  ff.stderr.on("data", (d) => { ffErr += d.toString(); });

  let cdp = null;
  try {
    await waitForHttp(`http://127.0.0.1:${PORT}/`);
    await waitForHttp(`http://127.0.0.1:${CDP_PORT}/json/list`);
    const targets = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/list`)).json();
    cdp = new CDPClient(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
    await cdp.ready;
    await cdp.send("Page.enable");
    await cdp.send("Runtime.enable");
    await cdp.send("Emulation.setDeviceMetricsOverride", {
      width: WIDTH, height: HEIGHT, deviceScaleFactor: 1, mobile: false,
    });
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?demo=1` });

    let ready = false;
    for (let i = 0; i < 160; i++) {
      const res = await cdp.send("Runtime.evaluate", { expression: "Boolean(window.__ISLE_3D__ && window.__ISLE_3D__.ready)", returnByValue: true });
      if (res?.result?.value === true) { ready = true; break; }
      await sleep(250);
    }
    if (!ready) throw new Error("Timed out waiting for __ISLE_3D__.ready");

    const tStart = Date.now();
    for (let f = 0; f < TOTAL_FRAMES; f++) {
      const t = (f / TOTAL_FRAMES) * DURATION;
      await cdp.send("Runtime.evaluate", {
        expression: `window.__ISLE_3D__.setTourTime(${t.toFixed(4)});`,
      });
      const { data } = await cdp.send("Page.captureScreenshot", { format: "jpeg", quality: 93 });
      const buf = Buffer.from(data, "base64");
      if (!ff.stdin.write(buf)) {
        await new Promise((res) => ff.stdin.once("drain", res));
      }
      if ((f + 1) % 60 === 0 || f === 0) {
        const elapsed = ((Date.now() - tStart) / 1000).toFixed(1);
        console.log(`Frame ${f + 1}/${TOTAL_FRAMES} (t=${t.toFixed(2)}s) elapsed=${elapsed}s`);
      }
    }

    ff.stdin.end();
    await new Promise((resolve, reject) => {
      ff.on("close", (code) => (code === 0 ? resolve() : reject(new Error(`ffmpeg exited ${code}: ${ffErr.slice(-800)}`))));
    });
    console.log("Saved 1080p tour video:", OUT_MP4, `(${(fs.statSync(OUT_MP4).size / 1024 / 1024).toFixed(2)} MB)`);
  } finally {
    if (cdp) cdp.close();
    chrome.kill("SIGKILL");
    server.kill("SIGKILL");
  }
}

main().catch((err) => { console.error(err); process.exit(1); });
