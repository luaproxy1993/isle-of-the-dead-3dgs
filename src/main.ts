import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import "./style.css";
import { createEnvironment, EnvironmentRig } from "./environment";
import { createStyxWater } from "./water";
import { createDriftingMist } from "./mist";
import { loadGaussianSplats, GaussianSplatCloud } from "./splatRenderer";
import { createWorldController, VantageKey, VANTAGES, setViewFit } from "./controls";
import { initDeviceDetection, onDeviceChange, device, DeviceInfo } from "./device";
import { createAudioController, AUDIO_LABELS, AudioState } from "./audio";
import { installIdleUiAutoHide } from "./idleUi";

type RenderMode = "hybrid" | "splats" | "mesh" | "clay";

declare global {
  interface Window {
    __ISLE_3D__?: {
      ready: boolean;
      setView: (v: VantageKey) => void;
      setMode: (m: RenderMode) => void;
      setTourTime: (t: number) => void;
      getStats: () => { triangles: number; splats: number; mode: RenderMode };
    };
    __ISLE_DEBUG__?: {
      device: DeviceInfo;
      audioState: () => AudioState;
  audioPlaying: () => boolean;
  audioWaitingForGesture: () => boolean;
  hudIdleHidden: () => boolean;
      controlMode: () => "orbit" | "walk";
      drawerOpen: () => boolean;
      reflectorSize: number;
      pixelRatio: () => number;
    };
  }
}

const bootDevice = initDeviceDetection();

const params = new URLSearchParams(window.location.search);
const isDemo = params.get("demo") === "1";
if (isDemo) document.body.classList.add("demo-mode");

const canvas = document.getElementById("webgl") as HTMLCanvasElement;
const renderer = new THREE.WebGLRenderer({
  canvas,
  antialias: true,
  powerPreference: "high-performance",
  preserveDrawingBuffer: isDemo,
});
renderer.setPixelRatio(bootDevice.pixelRatio);
renderer.setSize(bootDevice.width, bootDevice.height);
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.02;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.shadowMap.autoUpdate = false;
renderer.shadowMap.needsUpdate = true;

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(38, bootDevice.width / bootDevice.height, 0.25, 460);

const water = createStyxWater(scene, bootDevice.waterReflectorSize);
const mist = createDriftingMist(scene);

const walkHint = document.getElementById("walk-hint")!;
const btnOrbit = document.getElementById("btn-orbit")!;
const btnWalk = document.getElementById("btn-walk")!;

const controller = createWorldController(camera, canvas, (m) => {
  btnOrbit.classList.toggle("active", m === "orbit");
  btnWalk.classList.toggle("active", m === "walk");
  walkHint.classList.toggle("hidden", m !== "walk");
  updateTouchUi();
});

let env: EnvironmentRig | null = null;
let islandRoot: THREE.Group | null = null;
let splats: GaussianSplatCloud | null = null;
let currentMode: RenderMode = "hybrid";
let triangleCount = 0;

const boatNodes: THREE.Object3D[] = [];
let cypressNode: THREE.Object3D | null = null;

const origMaterials = new Map<THREE.Mesh, THREE.Material | THREE.Material[]>();
const clayMat = new THREE.MeshStandardMaterial({
  color: 0xc9c4bc,
  roughness: 0.90,
  metalness: 0.0,
  vertexColors: false,
});

function setRenderMode(mode: RenderMode) {
  currentMode = mode;
  if (islandRoot) {
    islandRoot.visible = mode !== "splats";
    islandRoot.traverse((obj) => {
      if ((obj as THREE.Mesh).isMesh) {
        const mesh = obj as THREE.Mesh;
        if (mode === "clay") {
          mesh.material = clayMat;
        } else {
          const orig = origMaterials.get(mesh);
          if (orig) mesh.material = orig;
        }
      }
    });
  }
  if (splats) splats.setMode(mode);

  document.querySelectorAll("#mode-group button").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-mode") === mode);
  });
}

// Soundtrack (default ON): 配乐: 死亡岛 (original tribute BGM + soft Styx water) → 仅水声 → 配乐: 关 → 配乐: 死亡岛
const btnAudio = document.getElementById("btn-audio")!;
const btnMusic = document.getElementById("btn-music")!;
const audioCaption = document.getElementById("audio-caption")!;
const audioCtl = createAudioController((st) => {
  btnAudio.textContent = AUDIO_LABELS[st];
  btnAudio.dataset.state = st;
  btnAudio.classList.toggle("active", st !== "off");
  btnMusic.dataset.state = st;
  btnMusic.classList.toggle("active", st !== "off");
  const short = st === "off" ? "配乐" : st === "bgm" ? "死亡岛" : "水声";
  btnMusic.querySelector(".music-label")!.textContent = short;
  btnMusic.setAttribute("aria-label", AUDIO_LABELS[st]);
  audioCaption.textContent = `${AUDIO_LABELS[st]} · 点击右上角 ♫ 切换`;
});
btnAudio.addEventListener("click", () => audioCtl.cycle());

btnMusic.addEventListener("click", () => audioCtl.cycle());

// Mobile / tablet settings drawer (collapsed by default)
const btnDrawer = document.getElementById("btn-drawer")!;
const drawer = document.getElementById("settings-drawer")!;
function setDrawer(open: boolean) {
  drawer.classList.toggle("open", open);
  btnDrawer.setAttribute("aria-expanded", String(open));
  btnDrawer.textContent = open ? "收起" : "设置";
}
btnDrawer.addEventListener("click", (e) => {
  e.stopPropagation();
  setDrawer(!drawer.classList.contains("open"));
});
document.addEventListener("pointerdown", (e) => {
  if (!drawer.classList.contains("open")) return;
  const t = e.target as Node;
  if (!drawer.contains(t) && !btnDrawer.contains(t)) setDrawer(false);
});

document.querySelectorAll("#mode-group button").forEach((btn) => {
  btn.addEventListener("click", () => {
    const m = btn.getAttribute("data-mode") as RenderMode;
    if (m) setRenderMode(m);
  });
});

document.querySelectorAll("#vantage-group button").forEach((btn) => {
  btn.addEventListener("click", () => {
    const v = btn.getAttribute("data-view") as VantageKey;
    if (v && VANTAGES[v]) {
      controller.flyTo(v);
      document.querySelectorAll("#vantage-group button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
    }
  });
});

drawer.addEventListener("click", (e) => {
  if ((e.target as HTMLElement).closest("button") && isCompactUi()) setDrawer(false);
});

btnOrbit.addEventListener("click", () => controller.setControlMode("orbit"));
btnWalk.addEventListener("click", () => controller.setControlMode("walk"));
document.getElementById("btn-voyage")!.addEventListener("click", () => controller.startVoyage());

let portraitFit = 1;
const BASE_VFOV = 38;
const BASE_HFOV = THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(BASE_VFOV / 2)) * (16 / 9)));
function applyViewport(d: DeviceInfo) {
  const aspect = d.width / Math.max(1, d.height);
  camera.aspect = aspect;
  const prevFit = portraitFit;
  portraitFit = 1;
  if (aspect < 1.2) {
    // Portrait / narrow: widen vertical FOV so the 1883 island keeps its horizontal framing.
    const vfov = THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(BASE_HFOV / 2)) / aspect));
    camera.fov = THREE.MathUtils.clamp(vfov, BASE_VFOV, 68);
    // Whatever horizontal coverage the FOV cap cannot recover is recovered by dollying back,
    // so the full 1883 island silhouette (incl. the far-right rock fin) stays in frame on phones.
    const halfH = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * aspect;
    const baseHalfH = Math.tan(THREE.MathUtils.degToRad(BASE_HFOV / 2));
    portraitFit = THREE.MathUtils.clamp(baseHalfH / halfH, 1, 2.4);
  } else {
    camera.fov = BASE_VFOV;
  }
  camera.updateProjectionMatrix();
  if (Math.abs(portraitFit - prevFit) > 1e-3 && controller.mode === "orbit") {
    const off = camera.position.clone().sub(controller.orbit.target);
    const dist = off.length();
    const next = THREE.MathUtils.clamp((dist / prevFit) * portraitFit, controller.orbit.minDistance, 260);
    if (dist > 1e-3) camera.position.copy(controller.orbit.target).addScaledVector(off.normalize(), next);
    controller.orbit.update();
  }
  controller.orbit.maxDistance = Math.max(115, 115 * portraitFit);
  setViewFit(portraitFit);
  renderer.setPixelRatio(d.pixelRatio);
  renderer.setSize(d.width, d.height);
  if (window.__ISLE_DEBUG__) window.__ISLE_DEBUG__.device = d;
}
onDeviceChange((d) => {
  applyViewport(d);
  updateTouchUi();
});
applyViewport(bootDevice);

// ---- Touch UI: gesture hint + virtual thumbstick ----
const gestureHint = document.getElementById("gesture-hint")!;
const joystick = document.getElementById("joystick")!;
const joystickKnob = document.getElementById("joystick-knob")!;
const devicePill = document.getElementById("device-pill")!;
let gestureHintTimer: number | null = null;
let gestureHintDismissed = false;

function isCompactUi() {
  return device.kind !== "desktop";
}

function showGestureHint() {
  if (!isCompactUi() || gestureHintDismissed || controller.mode !== "orbit") return;
  gestureHint.classList.add("show");
  if (gestureHintTimer !== null) window.clearTimeout(gestureHintTimer);
  gestureHintTimer = window.setTimeout(() => gestureHint.classList.remove("show"), 4500);
}
function dismissGestureHint() {
  gestureHintDismissed = true;
  gestureHint.classList.remove("show");
}
canvas.addEventListener("pointerdown", dismissGestureHint, { passive: true });

function updateTouchUi() {
  devicePill.textContent = device.kind === "tablet" ? "平板触控" : "触控模式";
  const showStick = device.isTouch && isCompactUi() && controller.mode === "walk";
  joystick.classList.toggle("hidden", !showStick);
  if (!showStick) resetStick();
  if (controller.mode !== "orbit") gestureHint.classList.remove("show");
  if (!isCompactUi()) {
    gestureHint.classList.remove("show");
    setDrawer(false);
  }
}

let stickPointer: number | null = null;
// 5 s idle → fade out all HUD; any touch / click / move / key → fade back in.
const idleUi = installIdleUiAutoHide(document.getElementById("hud")!, () => stickPointer !== null);
function resetStick() {
  stickPointer = null;
  joystick.classList.remove("active");
  joystickKnob.style.transform = "translate(0px, 0px)";
  controller.setMoveAxis(0, 0);
}
function moveStick(e: PointerEvent) {
  const rect = joystick.getBoundingClientRect();
  const cx = rect.left + rect.width / 2;
  const cy = rect.top + rect.height / 2;
  const maxR = rect.width / 2 - 22;
  let dx = e.clientX - cx;
  let dy = e.clientY - cy;
  const len = Math.hypot(dx, dy);
  if (len > maxR) {
    dx = (dx / len) * maxR;
    dy = (dy / len) * maxR;
  }
  joystickKnob.style.transform = `translate(${dx}px, ${dy}px)`;
  controller.setMoveAxis(dx / maxR, -dy / maxR);
}
joystick.addEventListener("pointerdown", (e) => {
  e.preventDefault();
  e.stopPropagation();
  if (stickPointer !== null) return;
  stickPointer = e.pointerId;
  joystick.classList.add("active");
  try { joystick.setPointerCapture(e.pointerId); } catch { /* ignore */ }
  moveStick(e);
});
joystick.addEventListener("pointermove", (e) => {
  if (e.pointerId !== stickPointer) return;
  e.preventDefault();
  moveStick(e);
});
const endStick = (e: PointerEvent) => {
  if (e.pointerId === stickPointer) resetStick();
};
joystick.addEventListener("pointerup", endStick);
joystick.addEventListener("pointercancel", endStick);
joystick.addEventListener("lostpointercapture", endStick);

let deterministicTime: number | null = null;
const clock = new THREE.Clock();

function renderFrame(t: number, dt: number) {
  if (env) env.update(t);
  water.update(t);
  mist.update(t);
  if (splats) splats.update(t);

  const bobY = Math.sin(t * 1.15) * 0.045;
  for (const n of boatNodes) n.position.y = (n.userData.baseY ?? 0) + bobY;
  if (cypressNode) {
    cypressNode.rotation.z = Math.sin(t * 0.72) * 0.004;
    cypressNode.rotation.x = Math.cos(t * 0.58) * 0.0025;
  }

  if (deterministicTime === null) controller.update(dt);
  renderer.render(scene, camera);
}

function animate() {
  requestAnimationFrame(animate);
  if (deterministicTime !== null) return;
  const dt = Math.min(clock.getDelta(), 0.05);
  const t = clock.getElapsedTime();
  renderFrame(t, dt);
}

async function boot() {
  const loaderStatus = document.getElementById("loader-status")!;
  const statsLine = document.getElementById("stats-line")!;

  const gltfLoader = new GLTFLoader();
  const maxAniso = Math.min(bootDevice.maxAnisotropy, renderer.capabilities.getMaxAnisotropy());

  const [envRig, islandGltf, boatGltf, splatCloud] = await Promise.all([
    createEnvironment(scene, renderer, bootDevice.shadowMapSize),
    gltfLoader.loadAsync("./assets/fal_island_opt.glb"),
    gltfLoader.loadAsync("./assets/fal_boat_opt.glb"),
    loadGaussianSplats(scene, "./assets/isle_3dgs.bin"),
  ]);

  env = envRig;
  splats = splatCloud;
  islandRoot = new THREE.Group();
  islandRoot.name = "IsleOfTheDeadRoot";

  const falIsland = islandGltf.scene;
  falIsland.scale.setScalar(60.0);
  falIsland.rotation.y = -Math.PI * 0.5;
  falIsland.position.set(0.0, 13.82, 0.0);
  islandRoot.add(falIsland);

  const falBoat = boatGltf.scene;
  falBoat.scale.setScalar(7.4);
  falBoat.rotation.y = Math.PI * 0.5 + 0.18;
  falBoat.position.set(-6.5, 0.93, 24.5);
  falBoat.userData.baseY = 0.93;
  boatNodes.push(falBoat);
  islandRoot.add(falBoat);

  islandRoot.traverse((obj) => {
    if ((obj as THREE.Mesh).isMesh) {
      const mesh = obj as THREE.Mesh;
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      if (mesh.geometry.index) triangleCount += mesh.geometry.index.count / 3;

      const mat = mesh.material as THREE.MeshStandardMaterial;
      if (mat && mat.isMeshStandardMaterial) {
        if (mat.map) mat.map.anisotropy = maxAniso;
        if (mat.normalMap) {
          mat.normalMap.anisotropy = maxAniso;
          mat.normalScale.set(1.05, 1.05);
        }
        if (mat.roughnessMap) mat.roughnessMap.anisotropy = maxAniso;
        mat.envMapIntensity = 0.92;
        mat.needsUpdate = true;
      }
      origMaterials.set(mesh, mesh.material);
    }
  });

  scene.add(islandRoot);

  const initView = (params.get("view") as VantageKey) || "hero";
  const initMode = (params.get("mode") as RenderMode) || "hybrid";
  if (VANTAGES[initView]) {
    controller.flyTo(initView, true);
    document.querySelectorAll("#vantage-group button").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-view") === initView);
    });
  }
  setRenderMode(initMode);

  statsLine.textContent = `360° 精雕建模 (${triangleCount.toLocaleString()} 三角面 · 2K PBR) · ${splats.count.toLocaleString()} 个各向异性 3D 高斯泼溅`;
  loaderStatus.textContent = "加载完成";
  document.getElementById("loader")!.classList.add("done");

  window.__ISLE_DEBUG__ = {
    device,
    audioState: () => audioCtl.state,
    audioPlaying: () => audioCtl.playing,
    audioWaitingForGesture: () => audioCtl.waitingForGesture,
    hudIdleHidden: () => idleUi.isHidden(),
    controlMode: () => controller.mode,
    drawerOpen: () => drawer.classList.contains("open"),
    reflectorSize: bootDevice.waterReflectorSize,
    pixelRatio: () => renderer.getPixelRatio(),
  };
  updateTouchUi();
  window.setTimeout(showGestureHint, 600);

  window.__ISLE_3D__ = {
    ready: true,
    setView(v: VantageKey) {
      if (VANTAGES[v]) {
        controller.flyTo(v, true);
        renderFrame(deterministicTime ?? 1.5, 0);
      }
    },
    setMode(m: RenderMode) {
      setRenderMode(m);
      renderFrame(deterministicTime ?? 1.5, 0);
    },
    setTourTime(t: number) {
      deterministicTime = t;
      const tourMode = controller.applyTourTime(t);
      if (currentMode !== tourMode) setRenderMode(tourMode);
      renderFrame(t, 0);
    },
    getStats() {
      return { triangles: Math.round(triangleCount), splats: splats ? splats.count : 0, mode: currentMode };
    },
  };

  renderFrame(1.5, 0);
  animate();
}

boot().catch((err) => {
  console.error("Boot failed:", err);
  const el = document.getElementById("loader-status");
  if (el) el.textContent = "加载失败: " + String(err);
});
