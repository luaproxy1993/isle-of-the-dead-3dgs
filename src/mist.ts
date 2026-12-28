import * as THREE from "three";

export interface DriftingMist {
  group: THREE.Group;
  update: (time: number) => void;
}

const MIST_VERT = /* glsl */ `
varying vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}
`;

const MIST_FRAG = /* glsl */ `
uniform float uTime;
uniform float uSeed;
uniform float uOpacity;
varying vec2 vUv;

float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p) {
  vec2 i = floor(p); vec2 f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(
    mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x),
    mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x),
    u.y
  );
}

void main() {
  vec2 centered = vUv * 2.0 - 1.0;
  float radial = exp(-dot(centered, centered) * 2.6);
  float n = noise(vUv * 4.5 + vec2(uTime * 0.08 + uSeed, uTime * 0.04));
  float a = radial * smoothstep(0.25, 0.85, n) * uOpacity;
  if (a < 0.005) discard;
  gl_FragColor = vec4(0.68, 0.67, 0.74, a);
}
`;

export function createDriftingMist(scene: THREE.Scene): DriftingMist {
  const group = new THREE.Group();
  const uniformsList: { uTime: { value: number } }[] = [];

  const patches: [number, number, number, number, number, number][] = [
    // [x, y, z, width, depth, opacity]
    [0.0, 0.45, 14.5, 22, 12, 0.14],
    [-9.5, 0.55, 19.5, 18, 11, 0.12],
    [10.5, 0.50, 16.5, 18, 10, 0.11],
    [0.0, 2.25, 1.5, 17, 15, 0.11],   // Sunken cypress courtyard floor mist
    [0.0, 2.45, -5.5, 15, 12, 0.12],
    [-16.0, 0.6, -18.0, 24, 14, 0.13],
    [14.0, 0.6, -19.0, 24, 14, 0.13],
  ];

  patches.forEach(([x, y, z, w, d, op], idx) => {
    const geo = new THREE.PlaneGeometry(w, d);
    geo.rotateX(-Math.PI / 2);
    const u = {
      uTime: { value: 0 },
      uSeed: { value: idx * 7.3 },
      uOpacity: { value: op },
    };
    uniformsList.push(u);
    const mat = new THREE.ShaderMaterial({
      vertexShader: MIST_VERT,
      fragmentShader: MIST_FRAG,
      uniforms: u,
      transparent: true,
      depthWrite: false,
      side: THREE.DoubleSide,
    });
    const m = new THREE.Mesh(geo, mat);
    m.position.set(x, y, z);
    group.add(m);
  });

  scene.add(group);
  return {
    group,
    update(time: number) {
      for (const u of uniformsList) u.uTime.value = time;
    },
  };
}
