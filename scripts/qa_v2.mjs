import { chromium } from "/workspace/rv-zombie-survival-build/node_modules/playwright/index.mjs";
import fs from "node:fs";

const BASE = process.argv[2] || "http://127.0.0.1:4178/isle-of-the-dead-3dgs/";
const OUT = "/workspace/isle-of-the-dead-3d-world/renders";
const ANDROID_UA = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36";

const browser = await chromium.launch({
  executablePath: "/usr/bin/google-chrome",
  headless: true,
  args: ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--autoplay-policy=no-user-gesture-required"],
});

async function shot(page, path) {
  const cdp = await page.context().newCDPSession(page);
  const { data } = await cdp.send("Page.captureScreenshot", { format: "png" });
  fs.writeFileSync(path, Buffer.from(data, "base64"));
  await cdp.detach();
}

function attach(page, log) {
  page.on("console", (m) => { if (m.type() === "error") log.errors.push("console: " + m.text()); });
  page.on("pageerror", (e) => log.errors.push("pageerror: " + e.message));
  page.on("response", (r) => { log.responses.push(r.status() + " " + r.url()); if (r.status() >= 400) log.bad.push(r.status() + " " + r.url()); });
  page.on("requestfailed", (r) => log.bad.push("failed " + r.url() + " " + (r.failure()?.errorText || "")));
}

async function waitReady(page) {
  await page.waitForFunction(() => window.__ISLE_3D__ && window.__ISLE_3D__.ready, null, { timeout: 180000 });
  await page.waitForTimeout(2500);
}

async function uiReport(page) {
  return page.evaluate(() => {
    const vis = (el) => {
      if (!el) return false;
      const cs = getComputedStyle(el);
      if (cs.display === "none" || cs.visibility === "hidden" || Number(cs.opacity) === 0) return false;
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    };
    const items = [];
    const push = (name, el) => { if (vis(el)) { const r = el.getBoundingClientRect(); items.push({ name, x: r.x, y: r.y, w: r.width, h: r.height }); } };
    push("title", document.querySelector(".title-card"));
    push("music", document.querySelector("#btn-music"));
    push("drawerBtn", document.querySelector("#btn-drawer"));
    push("controls", document.querySelector(".controls-bar"));
    if (document.querySelector("#settings-drawer")?.classList.contains("open") || document.documentElement.classList.contains("device-desktop")) {
      push("modeGroup", document.querySelector("#mode-group"));
      push("navGroup", document.querySelector("#nav-group"));
    }
    push("vantage", document.querySelector(".vantage-bar"));
    push("walkHint", document.querySelector("#walk-hint"));
    push("joystick", document.querySelector("#joystick"));
    const overlaps = [];
    const groups = [["title", "music"], ["title", "drawerBtn"], ["title", "controls"], ["title", "vantage"], ["controls", "vantage"], ["vantage", "joystick"], ["joystick", "title"], ["walkHint", "title"], ["walkHint", "vantage"], ["walkHint", "joystick"], ["modeGroup", "vantage"]];
    const by = Object.fromEntries(items.map((i) => [i.name, i]));
    for (const [a, b] of groups) {
      const A = by[a], B = by[b];
      if (!A || !B) continue;
      const ix = Math.min(A.x + A.w, B.x + B.w) - Math.max(A.x, B.x);
      const iy = Math.min(A.y + A.h, B.y + B.h) - Math.max(A.y, B.y);
      if (ix > 1 && iy > 1) overlaps.push(a + " x " + b);
    }
    // pairwise button overlap among visible buttons
    const btns = [...document.querySelectorAll("#hud button")].filter(vis).map((b) => ({ t: b.textContent.trim(), r: b.getBoundingClientRect() }));
    for (let i = 0; i < btns.length; i++) for (let j = i + 1; j < btns.length; j++) {
      const A = btns[i].r, B = btns[j].r;
      const ix = Math.min(A.right, B.right) - Math.max(A.left, B.left);
      const iy = Math.min(A.bottom, B.bottom) - Math.max(A.top, B.top);
      if (ix > 1 && iy > 1) overlaps.push("btn[" + btns[i].t + "] x btn[" + btns[j].t + "]");
    }
    const vw = window.innerWidth, vh = window.innerHeight;
    const uiArea = items.filter((i) => ["title", "music", "drawerBtn", "controls", "vantage", "joystick"].includes(i.name))
      .reduce((s, i) => s + i.w * i.h, 0);
    // controls contains music/drawer on mobile; avoid double count
    const area = items.filter((i) => (document.documentElement.classList.contains("device-desktop") ? ["title", "controls", "vantage"] : ["title", "music", "drawerBtn", "vantage", "joystick"]).includes(i.name)).reduce((s, i) => s + i.w * i.h, 0);
    return {
      classes: document.documentElement.className,
      device: window.__ISLE_DEBUG__?.device,
      reflectorSize: window.__ISLE_DEBUG__?.reflectorSize,
      pixelRatio: window.__ISLE_DEBUG__?.pixelRatio(),
      audioState: window.__ISLE_DEBUG__?.audioState(),
      drawerOpen: window.__ISLE_DEBUG__?.drawerOpen(),
      controlMode: window.__ISLE_DEBUG__?.controlMode(),
      stats: window.__ISLE_3D__?.getStats(),
      items, overlaps,
      uiCoveragePct: +(100 * area / (vw * vh)).toFixed(1),
      viewport: [vw, vh],
      fov: undefined,
    };
  });
}

const results = {};
let expandedAudio = null;

// ---------- Desktop 1280x720 ----------
{
  const log = { errors: [], bad: [], responses: [] };
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  attach(page, log);
  await page.goto(BASE, { waitUntil: "load", timeout: 120000 });
  await waitReady(page);
  const rep = await uiReport(page);
  // audio cycle on desktop
  const labels = [];
  for (let i = 0; i < 3; i++) {
    await page.click("#btn-audio", { force: true });
    await page.waitForTimeout(400);
    labels.push(await page.evaluate(() => document.getElementById("btn-audio").textContent + "|" + window.__ISLE_DEBUG__.audioState()));
  }
  await page.click("#btn-audio", { force: true }); // back to off
  await shot(page, OUT + "/qa_desktop_v2.png");
  results.desktop = { ...rep, audioCycle: labels, errors: log.errors, bad: log.bad, responses: log.responses };
  await ctx.close();
}

// ---------- Mobile portrait 412x915 ----------
{
  const log = { errors: [], bad: [], responses: [] };
  const ctx = await browser.newContext({
    viewport: { width: 412, height: 915 }, deviceScaleFactor: 2.625, isMobile: true, hasTouch: true, userAgent: ANDROID_UA,
  });
  const page = await ctx.newPage();
  attach(page, log);
  await page.goto(BASE, { waitUntil: "load", timeout: 120000 });
  await waitReady(page);
  await page.waitForTimeout(5000); // let gesture hint fade
  const collapsed = await uiReport(page);
  await shot(page, OUT + "/qa_mobile_collapsed.png");

  await page.locator("#btn-music").click({ force: true, timeout: 90000 });
  await page.waitForTimeout(1200);
  await page.evaluate(() => document.getElementById("btn-drawer").click());
  await page.waitForTimeout(500);
  expandedAudio = await page.evaluate(() => performance.getEntriesByType("resource").filter((e) => /m4a/.test(e.name)).map((e) => e.name.split("/").pop() + " " + e.responseStatus + " " + Math.round(e.decodedBodySize)));
  const audioInfo = await page.evaluate(() => ({
    state: window.__ISLE_DEBUG__.audioState(),
    label: document.querySelector("#btn-music .music-label").textContent,
    caption: document.getElementById("audio-caption").textContent,
  }));
  const expanded = await uiReport(page);
  await shot(page, OUT + "/qa_mobile_drawer.png");

  // Walk mode -> joystick visible
  if (!(await page.evaluate(() => window.__ISLE_DEBUG__.drawerOpen()))) await page.locator("#btn-drawer").click({ force: true, timeout: 90000 });
  await page.waitForTimeout(300);
  await page.locator('#btn-walk').click({ force: true, timeout: 90000 });
  await page.waitForTimeout(800);
  const walk = await uiReport(page);
  const joy = await page.evaluate(() => { const r = document.getElementById("joystick").getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height, hidden: document.getElementById("joystick").classList.contains("hidden") }; });
  await shot(page, OUT + "/qa_mobile_walk.png");

  // Landscape phone check
  if (!(await page.evaluate(() => window.__ISLE_DEBUG__.drawerOpen()))) await page.locator("#btn-drawer").click({ force: true, timeout: 90000 });
  await page.waitForTimeout(300);
  await page.locator('#btn-orbit').click({ force: true, timeout: 90000 });
  await page.locator("#btn-drawer").click({ force: true, timeout: 90000 });
  await page.setViewportSize({ width: 915, height: 412 });
  await page.waitForTimeout(1200);
  const land = await page.evaluate(() => ({ classes: document.documentElement.className, kind: window.__ISLE_DEBUG__.device.kind }));
  await shot(page, OUT + "/qa_mobile_landscape.png");

  results.mobile = { audioResources: expandedAudio, collapsed, expanded, audioInfo, walk: { ...walk, joystick: joy }, landscape: land, errors: log.errors, bad: log.bad, responses: log.responses };
  await ctx.close();
}

// ---------- Tablet 820x1180 touch ----------
{
  const log = { errors: [], bad: [], responses: [] };
  const ctx = await browser.newContext({ viewport: { width: 820, height: 1180 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true,
    userAgent: "Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1" });
  const page = await ctx.newPage();
  attach(page, log);
  await page.goto(BASE, { waitUntil: "load", timeout: 120000 });
  await waitReady(page);
  const rep = await uiReport(page);
  results.tablet = { classes: rep.classes, kind: rep.device?.kind, reflectorSize: rep.reflectorSize, pixelRatio: rep.pixelRatio, overlaps: rep.overlaps, errors: log.errors, bad: log.bad };
  await ctx.close();
}

await browser.close();
fs.writeFileSync(OUT + "/qa_v2_report.json", JSON.stringify(results, null, 2));
const slim = JSON.parse(JSON.stringify(results));
for (const k of Object.keys(slim)) delete slim[k].responses;
if (slim.mobile) delete slim.mobile.responses;
console.log(JSON.stringify(slim, null, 1));
