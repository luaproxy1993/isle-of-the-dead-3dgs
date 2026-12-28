import * as THREE from "three";

export interface GaussianSplatCloud {
  mesh: THREE.Mesh;
  count: number;
  setMode: (mode: "hybrid" | "splats" | "mesh" | "clay") => void;
  update: (time: number) => void;
}

const SPLAT_VERT = /* glsl */ `
attribute vec3 aPos;
attribute vec3 aNormal;
attribute vec2 aScale;
attribute vec3 aColor;
attribute float aMeta;

uniform float uTime;
uniform float uScaleMul;
uniform float uNormalPush;

varying vec2 vQuadUv;
varying vec3 vColor;
varying vec3 vWorldPos;
varying vec3 vWorldNormal;
varying float vOpacity;
varying float vGroup;

void main() {
  vQuadUv = uv * 2.0 - 1.0;

  float gid = floor(aMeta * 0.5 + 0.001);
  float opacity = clamp(aMeta - gid * 2.0, 0.1, 1.0);
  vOpacity = opacity;
  vGroup = gid;

  vec3 pos = aPos;
  vec3 nrm = normalize(aNormal);

  if (gid > 0.5 && gid < 1.5) {
    float hFactor = clamp((pos.y - 2.0) / 24.0, 0.0, 1.0);
    float sway = hFactor * hFactor;
    pos.x += sin(uTime * 0.95 + pos.z * 0.35 + pos.y * 0.18) * 0.22 * sway;
    pos.z += cos(uTime * 0.78 + pos.x * 0.30) * 0.14 * sway;
  } else if (gid > 1.5 && gid < 2.5) {
    pos.y += sin(uTime * 1.15) * 0.045;
  }

  vec3 upRef = abs(nrm.y) > 0.92 ? vec3(1.0, 0.0, 0.0) : vec3(0.0, 1.0, 0.0);
  vec3 T = normalize(cross(upRef, nrm));
  vec3 B = normalize(cross(nrm, T));

  vec3 camRight = vec3(viewMatrix[0][0], viewMatrix[1][0], viewMatrix[2][0]);
  vec3 camUp    = vec3(viewMatrix[0][1], viewMatrix[1][1], viewMatrix[2][1]);
  float bbMix = (gid > 0.5 && gid < 1.5) ? 0.50 : ((gid > 2.5) ? 0.85 : 0.08);

  vec3 axisX = normalize(mix(T, camRight, bbMix));
  vec3 axisY = normalize(mix(B, camUp, bbMix));

  vec2 rad = aScale * uScaleMul;
  vec3 worldPos = pos + nrm * uNormalPush + (axisX * position.x * rad.x + axisY * position.y * rad.y);

  vWorldPos = worldPos;
  vWorldNormal = nrm;
  vColor = aColor;

  gl_Position = projectionMatrix * viewMatrix * vec4(worldPos, 1.0);
}
`;

const SPLAT_FRAG = /* glsl */ `
uniform float uOpacityMul;
uniform float uAlphaCut;
uniform vec3 uSunDir;
uniform vec3 uSunColor;
uniform vec3 uFogColor;
uniform float uFogDensity;

varying vec2 vQuadUv;
varying vec3 vColor;
varying vec3 vWorldPos;
varying vec3 vWorldNormal;
varying float vOpacity;
varying float vGroup;

void main() {
  float r2 = dot(vQuadUv, vQuadUv);
  if (r2 > 1.0) discard;

  float gauss = exp(-r2 * 3.2);
  float alpha = gauss * vOpacity * uOpacityMul;
  if (alpha < uAlphaCut) discard;

  vec3 N = normalize(vWorldNormal);
  float ndl = max(dot(N, uSunDir), 0.0);
  float hemi = N.y * 0.5 + 0.5;

  // Böcklin 1883 cool indigo shadow fill + warm golden-amber key light
  vec3 ambient = mix(vec3(0.32, 0.35, 0.45), vec3(0.62, 0.68, 0.82), hemi);
  vec3 lit = vColor * (ambient * 0.92 + uSunColor * ndl * 1.05);

  // Subtle warm sanctuary brazier glow inside courtyard
  float dCourtyard = length(vWorldPos.xz - vec2(0.0, 2.0));
  float brazierGlow = exp(-dCourtyard * 0.14) * exp(-max(vWorldPos.y - 2.2, 0.0) * 0.26);
  // Pure 1883 twilight mood (no orange brazier tint)

  if (vGroup > 2.5) {
    lit = vec3(1.6, 0.90, 0.34);
  }

  float dist = length(cameraPosition - vWorldPos);
  float fogF = 1.0 - exp(-uFogDensity * uFogDensity * dist * dist);
  lit = mix(lit, uFogColor, clamp(fogF, 0.0, 1.0));

  gl_FragColor = vec4(lit, uOpacityMul > 0.9 ? 1.0 : clamp(alpha, 0.0, 1.0));
}
`;

export async function loadGaussianSplats(
  scene: THREE.Scene,
  url = "./assets/isle_3dgs.bin"
): Promise<GaussianSplatCloud> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Failed to fetch 3DGS binary: ${res.status}`);
  const buf = await res.arrayBuffer();
  const count = new DataView(buf).getUint32(0, true);
  const floats = new Float32Array(buf, 4);

  const aPos = new Float32Array(count * 3);
  const aNormal = new Float32Array(count * 3);
  const aScale = new Float32Array(count * 2);
  const aColor = new Float32Array(count * 3);
  const aMeta = new Float32Array(count);

  for (let i = 0; i < count; i++) {
    const o = i * 12;
    const i3 = i * 3;
    const i2 = i * 2;
    aPos[i3] = floats[o]; aPos[i3 + 1] = floats[o + 1]; aPos[i3 + 2] = floats[o + 2];
    aNormal[i3] = floats[o + 3]; aNormal[i3 + 1] = floats[o + 4]; aNormal[i3 + 2] = floats[o + 5];
    aScale[i2] = floats[o + 6]; aScale[i2 + 1] = floats[o + 7];
    aColor[i3] = floats[o + 8]; aColor[i3 + 1] = floats[o + 9]; aColor[i3 + 2] = floats[o + 10];
    aMeta[i] = floats[o + 11];
  }

  const baseQuad = new THREE.PlaneGeometry(2.0, 2.0, 1, 1);
  const geo = new THREE.InstancedBufferGeometry();
  geo.index = baseQuad.index;
  geo.attributes.position = baseQuad.attributes.position;
  geo.attributes.uv = baseQuad.attributes.uv;
  geo.instanceCount = count;

  geo.setAttribute("aPos", new THREE.InstancedBufferAttribute(aPos, 3));
  geo.setAttribute("aNormal", new THREE.InstancedBufferAttribute(aNormal, 3));
  geo.setAttribute("aScale", new THREE.InstancedBufferAttribute(aScale, 2));
  geo.setAttribute("aColor", new THREE.InstancedBufferAttribute(aColor, 3));
  geo.setAttribute("aMeta", new THREE.InstancedBufferAttribute(aMeta, 1));

  const sunDir = new THREE.Vector3(-34, 21, 40).normalize();
  const uniforms = {
    uTime: { value: 0 },
    uScaleMul: { value: 0.82 },
    uNormalPush: { value: 0.018 },
    uOpacityMul: { value: 0.28 },
    uAlphaCut: { value: 0.04 },
    uSunDir: { value: sunDir },
    uSunColor: { value: new THREE.Color(0xf3ece2) },
    uFogColor: { value: new THREE.Color(0x7c8498) },
    uFogDensity: { value: 0.0032 },
  };

  const mat = new THREE.ShaderMaterial({
    vertexShader: SPLAT_VERT,
    fragmentShader: SPLAT_FRAG,
    uniforms,
    transparent: true,
    depthTest: true,
    depthWrite: false,
    side: THREE.DoubleSide,
  });

  const mesh = new THREE.Mesh(geo, mat);
  mesh.frustumCulled = false;
  mesh.renderOrder = 2;
  scene.add(mesh);

  function setMode(mode: "hybrid" | "splats" | "mesh" | "clay") {
    if (mode === "hybrid") {
      mesh.visible = true;
      uniforms.uScaleMul.value = 0.78;
      uniforms.uNormalPush.value = 0.015;
      uniforms.uOpacityMul.value = 0.22;
      uniforms.uAlphaCut.value = 0.04;
      mat.transparent = true;
      mat.depthWrite = false;
      mesh.renderOrder = 2;
    } else if (mode === "splats") {
      mesh.visible = true;
      uniforms.uScaleMul.value = 1.95;
      uniforms.uNormalPush.value = 0.0;
      uniforms.uOpacityMul.value = 1.0;
      uniforms.uAlphaCut.value = 0.08;
      mat.transparent = false;
      mat.depthWrite = true;
      mesh.renderOrder = 0;
    } else {
      mesh.visible = false;
    }
  }

  function update(t: number) {
    uniforms.uTime.value = t;
  }

  return { mesh, count, setMode, update };
}
