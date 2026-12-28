import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import "./style.css";
import { createEnvironment, EnvironmentRig } from "./environment";
import { createStyxWater } from "./water";
import { createDriftingMist } from "./mist";
import { loadGaussianSplats, GaussianSplatCloud } from "./splatRenderer";
import { createWorldController, VantageKey, VANTAGES } from "./controls";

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
  }
}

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
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.02;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.shadowMap.autoUpdate = false;
renderer.shadowMap.needsUpdate = true;

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(38, window.innerWidth / window.innerHeight, 0.25, 460);

const water = createStyxWater(scene);
const mist = createDriftingMist(scene);

const walkHint = document.getElementById("walk-hint")!;
const btnOrbit = document.getElementById("btn-orbit")!;
const btnWalk = document.getElementById("btn-walk")!;

const controller = createWorldController(camera, canvas, (m) => {
  btnOrbit.classList.toggle("active", m === "orbit");
  btnWalk.classList.toggle("active", m === "walk");
  walkHint.classList.toggle("hidden", m !== "walk");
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

// Ambient audio toggle
const audio = new Audio("./assets/ambient.m4a");
audio.loop = true;
audio.volume = 0.55;
let audioOn = false;
const btnAudio = document.getElementById("btn-audio")!;
btnAudio.addEventListener("click", () => {
  audioOn = !audioOn;
  if (audioOn) {
    audio.play().catch(() => {});
    btnAudio.textContent = "环境音: 开";
    btnAudio.classList.add("active");
  } else {
    audio.pause();
    btnAudio.textContent = "环境音: 关";
    btnAudio.classList.remove("active");
  }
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

btnOrbit.addEventListener("click", () => controller.setControlMode("orbit"));
btnWalk.addEventListener("click", () => controller.setControlMode("walk"));
document.getElementById("btn-voyage")!.addEventListener("click", () => controller.startVoyage());

window.addEventListener("resize", () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
});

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
  const maxAniso = Math.min(8, renderer.capabilities.getMaxAnisotropy());

  const [envRig, islandGltf, boatGltf, splatCloud] = await Promise.all([
    createEnvironment(scene, renderer),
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
