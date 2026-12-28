import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";

export type VantageKey = "hero" | "boat" | "dock" | "interior" | "colonnade" | "back" | "aerial" | "splats_oblique";

export interface VantageDef {
  key: VantageKey;
  pos: [number, number, number];
  target: [number, number, number];
}

export const VANTAGES: Record<VantageKey, VantageDef> = {
  hero: {
    key: "hero",
    pos: [0.0, 4.8, 70.0],
    target: [0.0, 11.4, 0.0],
  },
  boat: {
    key: "boat",
    pos: [-12.5, 3.2, 36.0],
    target: [-2.5, 4.2, 16.0],
  },
  dock: {
    key: "dock",
    pos: [0.0, 3.2, 22.0],
    target: [0.0, 6.8, 2.0],
  },
  interior: {
    key: "interior",
    pos: [-2.6, 5.2, 24.0],
    target: [2.2, 10.6, -2.0],
  },
  colonnade: {
    key: "colonnade",
    pos: [-9.5, 6.2, 4.0],
    target: [10.0, 7.2, 4.0],
  },
  back: {
    key: "back",
    pos: [18.0, 16.5, -62.0],
    target: [0.0, 9.5, -2.0],
  },
  aerial: {
    key: "aerial",
    pos: [36.0, 38.0, 48.0],
    target: [0.0, 6.5, 0.0],
  },
  splats_oblique: {
    key: "splats_oblique",
    pos: [32.0, 15.5, 50.0],
    target: [0.0, 8.8, 0.0],
  },
};

let viewFit = 1;
/** Portrait phones dolly back so the island keeps its horizontal framing. */
export function setViewFit(f: number) {
  viewFit = f;
}
function fitPos(pos: [number, number, number], target: [number, number, number]) {
  const t = new THREE.Vector3(...target);
  return t.add(new THREE.Vector3(...pos).sub(t).multiplyScalar(viewFit));
}

export interface WorldController {
  mode: "orbit" | "walk";
  orbit: OrbitControls;
  setControlMode: (m: "orbit" | "walk") => void;
  flyTo: (key: VantageKey, instant?: boolean) => void;
  startVoyage: () => void;
  applyTourTime: (t: number) => "hybrid" | "splats";
  update: (dt: number) => void;
  /** Virtual thumbstick axis: x = strafe right (+), y = forward (+), each in [-1, 1]. */
  setMoveAxis: (x: number, y: number) => void;
}

function sampleWalkableHeight(x: number, z: number): number | null {
  // Grand sculpted stone staircase ascending from waterline (z=20) to inner courtyard (z=11)
  if (Math.abs(x) <= 6.2 && z >= 11.0 && z <= 20.5) {
    const t = THREE.MathUtils.clamp((20.0 - z) / 9.0, 0, 1);
    return 0.45 + t * 3.00;
  }
  // Wide paved central sanctuary amphitheater courtyard
  const dx = x / 12.8;
  const dz = (z - 0.5) / 11.5;
  if (dx * dx + dz * dz <= 1.0) {
    return 3.45 + Math.max(0, -z) * 0.03;
  }
  return null;
}

export function createWorldController(
  camera: THREE.PerspectiveCamera,
  canvas: HTMLCanvasElement,
  onModeChange?: (mode: "orbit" | "walk") => void
): WorldController {
  const orbit = new OrbitControls(camera, canvas);
  orbit.enableDamping = true;
  orbit.dampingFactor = 0.06;
  orbit.maxPolarAngle = Math.PI * 0.495;
  orbit.minPolarAngle = 0.08;
  orbit.minDistance = 4.5;
  orbit.maxDistance = 115.0;
  orbit.target.set(...VANTAGES.hero.target);
  camera.position.set(...VANTAGES.hero.pos);
  orbit.update();

  let mode: "orbit" | "walk" = "orbit";
  let yaw = 0;
  let pitch = 0;
  let walkBob = 0;

  let flight: null | {
    t: number; dur: number;
    p0: THREE.Vector3; p1: THREE.Vector3;
    t0: THREE.Vector3; t1: THREE.Vector3;
    arc: number;
  } = null;

  let voyage: null | { t: number; dur: number } = null;

  const keys = new Set<string>();
  let draggingLook = false;
  let lastMouseX = 0;
  let lastMouseY = 0;

  window.addEventListener("keydown", (e) => {
    keys.add(e.code);
    if (e.code === "Tab") {
      e.preventDefault();
      setControlMode(mode === "orbit" ? "walk" : "orbit");
    }
  });
  window.addEventListener("keyup", (e) => keys.delete(e.code));

  // Look-around in walk mode: mouse drag, 1-finger touch drag, or pointer lock.
  let lookPointerId: number | null = null;
  canvas.addEventListener("pointerdown", (e) => {
    if (mode !== "walk") return;
    if (e.pointerType === "mouse" && e.button !== 0) return;
    if (lookPointerId !== null) return; // ignore extra fingers (pinch etc.)
    lookPointerId = e.pointerId;
    draggingLook = true;
    lastMouseX = e.clientX;
    lastMouseY = e.clientY;
  });
  const endLook = (e: PointerEvent) => {
    if (lookPointerId === e.pointerId) {
      lookPointerId = null;
      draggingLook = false;
    }
  };
  window.addEventListener("pointerup", endLook);
  window.addEventListener("pointercancel", endLook);
  window.addEventListener("pointermove", (e) => {
    if (mode !== "walk") return;
    if (e.pointerType === "mouse" && document.pointerLockElement === canvas) {
      yaw -= e.movementX * 0.0022;
      pitch = THREE.MathUtils.clamp(pitch - e.movementY * 0.0022, -1.15, 1.15);
      return;
    }
    if (draggingLook && e.pointerId === lookPointerId) {
      const dx = e.clientX - lastMouseX;
      const dy = e.clientY - lastMouseY;
      lastMouseX = e.clientX;
      lastMouseY = e.clientY;
      const sens = e.pointerType === "touch" ? 0.005 : 0.004;
      yaw -= dx * sens;
      pitch = THREE.MathUtils.clamp(pitch - dy * sens, -1.15, 1.15);
    }
  });

  let axisX = 0;
  let axisY = 0;
  function setMoveAxis(x: number, y: number) {
    axisX = THREE.MathUtils.clamp(x, -1, 1);
    axisY = THREE.MathUtils.clamp(y, -1, 1);
  }

  function syncWalkAnglesFromCamera() {
    const dir = new THREE.Vector3();
    camera.getWorldDirection(dir);
    yaw = Math.atan2(-dir.x, -dir.z);
    pitch = Math.asin(THREE.MathUtils.clamp(dir.y, -0.95, 0.95));
  }

  function setControlMode(next: "orbit" | "walk") {
    voyage = null;
    flight = null;
    mode = next;
    orbit.enabled = mode === "orbit";
    if (mode === "walk") {
      const h = sampleWalkableHeight(camera.position.x, camera.position.z);
      if (h === null) {
        camera.position.set(0.0, 4.9, 12.5);
        yaw = 0.0;
        pitch = 0.08;
      } else {
        camera.position.y = h + 1.72;
        syncWalkAnglesFromCamera();
      }
    } else {
      if (document.pointerLockElement === canvas) document.exitPointerLock();
      const dir = new THREE.Vector3();
      camera.getWorldDirection(dir);
      orbit.target.copy(camera.position).addScaledVector(dir, 14.0);
      orbit.update();
    }
    onModeChange?.(mode);
  }

  function flyTo(key: VantageKey, instant = false) {
    voyage = null;
    if (mode === "walk") setControlMode("orbit");
    const v = VANTAGES[key];
    if (instant) {
      flight = null;
      camera.position.copy(fitPos(v.pos, v.target));
      orbit.target.set(...v.target);
      orbit.update();
      return;
    }
    const p0 = camera.position.clone();
    const p1 = fitPos(v.pos, v.target);
    const dist = p0.distanceTo(p1);
    flight = {
      t: 0,
      dur: THREE.MathUtils.clamp(dist * 0.04, 1.1, 2.4),
      p0, p1,
      t0: orbit.target.clone(),
      t1: new THREE.Vector3(...v.target),
      arc: Math.min(dist * 0.14, 6.0),
    };
  }

  function startVoyage() {
    flight = null;
    if (mode === "walk") setControlMode("orbit");
    voyage = { t: 0, dur: 11.0 };
  }

  const tourPosCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(0.0, 4.8, 70.0),     // 0.0s Exact 1883 Hero Framing
    new THREE.Vector3(-8.5, 2.8, 34.0),    // 2.6s Gliding Past Sculpted Charon's Boat
    new THREE.Vector3(0.2, 3.2, 22.5),     // 4.8s Approaching Low Stone Seawall Water-Gate
    new THREE.Vector3(1.2, 4.6, 16.5),     // 6.8s Entering Shadowed Cypress Sanctuary Harbor
    new THREE.Vector3(0.0, 8.5, 12.5),     // 8.6s Rising Inside the Twin-Cliff Cypress Canyon
    new THREE.Vector3(-28.0, 18.0, 26.0),  // 10.6s Sweeping Past West Rock-Cut Tomb Cliff
    new THREE.Vector3(-38.0, 18.0, -28.0), // 12.8s Orbiting Around West Back Cliff
    new THREE.Vector3(10.0, 17.0, -60.0),  // 14.8s Directly BEHIND Island (Pure 3DGS 360°!)
    new THREE.Vector3(44.0, 20.0, -14.0),  // 16.8s Sweeping Past Detached Far-Right Rock Fin
    new THREE.Vector3(34.0, 34.0, 48.0),   // 18.4s Dramatic Aerial Overview
    new THREE.Vector3(2.0, 5.4, 68.0),     // 20.0s Closing Exact 1883 Twilight Vista
  ]);

  const tourTargetCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(0.0, 11.4, 0.0),
    new THREE.Vector3(-3.0, 5.5, 14.0),
    new THREE.Vector3(0.0, 6.8, 2.0),
    new THREE.Vector3(-1.0, 9.2, -2.5),
    new THREE.Vector3(0.0, 11.5, -4.0),
    new THREE.Vector3(0.0, 10.5, 0.0),
    new THREE.Vector3(0.0, 9.5, -2.0),
    new THREE.Vector3(0.0, 9.0, -2.0),
    new THREE.Vector3(2.0, 9.5, 0.0),
    new THREE.Vector3(0.0, 7.5, 0.0),
    new THREE.Vector3(0.0, 11.2, 0.0),
  ]);

  function applyTourTime(t: number): "hybrid" | "splats" {
    const u = THREE.MathUtils.clamp(t / 20.0, 0, 1);
    const p = tourPosCurve.getPointAt(u);
    const tgt = tourTargetCurve.getPointAt(u);
    camera.position.copy(p);
    camera.lookAt(tgt);
    orbit.target.copy(tgt);
    return t >= 13.0 && t <= 16.4 ? "splats" : "hybrid";
  }

  function update(dt: number) {
    if (voyage) {
      voyage.t += dt;
      const u = THREE.MathUtils.clamp(voyage.t / voyage.dur, 0, 1);
      const cu = u * 0.43;
      const p = tourPosCurve.getPointAt(cu);
      const tgt = tourTargetCurve.getPointAt(cu);
      camera.position.copy(p);
      camera.lookAt(tgt);
      orbit.target.copy(tgt);
      if (u >= 1.0) voyage = null;
      return;
    }

    if (flight) {
      flight.t += dt;
      const u = THREE.MathUtils.clamp(flight.t / flight.dur, 0, 1);
      const e = u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2;
      camera.position.lerpVectors(flight.p0, flight.p1, e);
      camera.position.y += Math.sin(u * Math.PI) * flight.arc;
      orbit.target.lerpVectors(flight.t0, flight.t1, e);
      orbit.update();
      if (u >= 1.0) flight = null;
      return;
    }

    if (mode !== "walk") {
      axisX = 0;
      axisY = 0;
    }

    if (mode === "walk") {
      const fwd = new THREE.Vector3(-Math.sin(yaw), 0, -Math.cos(yaw));
      const right = new THREE.Vector3(Math.cos(yaw), 0, -Math.sin(yaw));
      const move = new THREE.Vector3();
      if (keys.has("KeyW") || keys.has("ArrowUp")) move.add(fwd);
      if (keys.has("KeyS") || keys.has("ArrowDown")) move.sub(fwd);
      if (keys.has("KeyD") || keys.has("ArrowRight")) move.add(right);
      if (keys.has("KeyA") || keys.has("ArrowLeft")) move.sub(right);
      const axisMag = Math.min(1, Math.hypot(axisX, axisY));
      if (axisMag > 0.08) {
        move.addScaledVector(fwd, axisY);
        move.addScaledVector(right, axisX);
      }
      if (move.lengthSq() > 0) {
        move.normalize();
        const speed = (keys.has("ShiftLeft") ? 7.5 : 4.2) * (axisMag > 0.08 ? Math.max(0.25, axisMag) : 1);
        move.multiplyScalar(speed * dt);
        const nx = camera.position.x + move.x;
        const nz = camera.position.z + move.z;
        const h = sampleWalkableHeight(nx, nz);
        if (h !== null) {
          camera.position.x = nx;
          camera.position.z = nz;
          camera.position.y = THREE.MathUtils.lerp(camera.position.y, h + 1.72, Math.min(1, dt * 10));
        }
      }
      const lookDir = new THREE.Vector3(
        -Math.sin(yaw) * Math.cos(pitch),
        Math.sin(pitch),
        -Math.cos(yaw) * Math.cos(pitch)
      );
      camera.lookAt(camera.position.clone().add(lookDir));
      return;
    }

    orbit.update();
  }

  return {
    get mode() { return mode; },
    orbit,
    setControlMode,
    flyTo,
    startVoyage,
    applyTourTime,
    update,
    setMoveAxis,
  };
}
