// Device detection + adaptive quality profile (mobile / tablet / desktop).

export type DeviceKind = "mobile" | "tablet" | "desktop";
export type Orientation = "portrait" | "landscape";
export type OsHint = "ios" | "android" | "desktop";

export interface DeviceInfo {
  kind: DeviceKind;
  orientation: Orientation;
  isTouch: boolean;
  coarsePointer: boolean;
  os: OsHint;
  width: number;
  height: number;
  dpr: number;
  dprCap: number;
  pixelRatio: number;
  waterReflectorSize: number;
  shadowMapSize: number;
  maxAnisotropy: number;
}

type Listener = (d: DeviceInfo) => void;

const listeners = new Set<Listener>();

function viewport() {
  const vv = window.visualViewport;
  const width = Math.round(vv?.width ?? window.innerWidth ?? document.documentElement.clientWidth);
  const height = Math.round(vv?.height ?? window.innerHeight ?? document.documentElement.clientHeight);
  return { width, height };
}

function detectOs(ua: string, touch: boolean): OsHint {
  if (/android/i.test(ua)) return "android";
  if (/iphone|ipod|ipad/i.test(ua)) return "ios";
  // iPadOS 13+ reports itself as a Mac, but a Mac has no multi-touch.
  if (/macintosh/i.test(ua) && touch && navigator.maxTouchPoints > 1) return "ios";
  return "desktop";
}

export function detectDevice(): DeviceInfo {
  const { width, height } = viewport();
  const coarsePointer = typeof matchMedia === "function" && matchMedia("(pointer: coarse)").matches;
  const noHover = typeof matchMedia === "function" && matchMedia("(hover: none)").matches;
  const touchPoints = navigator.maxTouchPoints || 0;
  const ua = navigator.userAgent || "";
  const uaMobile = /android|iphone|ipod|ipad|mobile|silk/i.test(ua) || (/macintosh/i.test(ua) && touchPoints > 1);
  const isTouch = touchPoints > 0 || coarsePointer || "ontouchstart" in window;
  const touchLike = isTouch && (coarsePointer || noHover || uaMobile);
  const shortSide = Math.min(width, height);
  const longSide = Math.max(width, height);

  let kind: DeviceKind;
  if (width < 768 || (touchLike && shortSide < 600 && longSide < 1024)) {
    // Phones, including landscape phones whose width exceeds 768px.
    kind = "mobile";
  } else if (touchLike && (width <= 1024 || shortSide <= 1024)) {
    kind = "tablet";
  } else {
    kind = "desktop";
  }

  const orientation: Orientation = height >= width ? "portrait" : "landscape";
  const dprCap = kind === "mobile" ? 1.5 : kind === "tablet" ? 1.75 : 2.0;
  const dpr = window.devicePixelRatio || 1;
  return {
    kind,
    orientation,
    isTouch,
    coarsePointer,
    os: detectOs(ua, isTouch),
    width,
    height,
    dpr,
    dprCap,
    pixelRatio: Math.min(dpr, dprCap),
    waterReflectorSize: kind === "mobile" ? 512 : kind === "tablet" ? 768 : 1024,
    shadowMapSize: kind === "mobile" ? 1024 : kind === "tablet" ? 2048 : 4096,
    maxAnisotropy: kind === "mobile" ? 4 : 8,
  };
}

const CLASS_LIST = [
  "device-mobile", "device-tablet", "device-desktop",
  "is-touch", "no-touch",
  "orient-portrait", "orient-landscape",
  "os-ios", "os-android", "os-desktop",
];

export function applyDeviceClasses(d: DeviceInfo) {
  const root = document.documentElement;
  root.classList.remove(...CLASS_LIST);
  root.classList.add("device-" + d.kind);
  root.classList.add(d.isTouch ? "is-touch" : "no-touch");
  root.classList.add("orient-" + d.orientation);
  root.classList.add("os-" + d.os);
  root.dataset.device = d.kind;
}

export let device: DeviceInfo = detectDevice();

function refresh() {
  const next = detectDevice();
  const changed =
    next.kind !== device.kind ||
    next.orientation !== device.orientation ||
    next.width !== device.width ||
    next.height !== device.height ||
    next.pixelRatio !== device.pixelRatio;
  device = next;
  applyDeviceClasses(device);
  if (changed) listeners.forEach((fn) => fn(device));
}

let started = false;
export function initDeviceDetection(): DeviceInfo {
  device = detectDevice();
  applyDeviceClasses(device);
  if (!started) {
    started = true;
    window.addEventListener("resize", refresh);
    window.addEventListener("orientationchange", () => {
      refresh();
      // Some mobile browsers report stale sizes during the orientation event.
      setTimeout(refresh, 250);
    });
    window.visualViewport?.addEventListener("resize", refresh);
    if (typeof matchMedia === "function") {
      try { matchMedia("(pointer: coarse)").addEventListener("change", refresh); } catch { /* older Safari */ }
    }
  }
  return device;
}

export function onDeviceChange(fn: Listener) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
