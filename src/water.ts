import * as THREE from "three";
import { Reflector } from "three/examples/jsm/objects/Reflector.js";

export interface StyxWater {
  mesh: THREE.Object3D;
  update: (time: number) => void;
}

export function createStyxWater(scene: THREE.Scene, reflectorSize = 1024): StyxWater {
  const geo = new THREE.PlaneGeometry(460, 460);

  const customShader = {
    name: "StyxMirrorReflectorShader",
    uniforms: {
      color: { value: new THREE.Color(0x9ba5b8) },
      tDiffuse: { value: null },
      textureMatrix: { value: new THREE.Matrix4() },
      uTime: { value: 0 },
      uFogColor: { value: new THREE.Color(0x7c8498) },
      uFogDensity: { value: 0.0032 },
    },
    vertexShader: /* glsl */ `
      uniform mat4 textureMatrix;
      varying vec4 vUv;
      varying vec3 vWorldPos;
      void main() {
        vUv = textureMatrix * vec4(position, 1.0);
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorldPos = wp.xyz;
        gl_Position = projectionMatrix * viewMatrix * wp;
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 color;
      uniform sampler2D tDiffuse;
      uniform float uTime;
      uniform vec3 uFogColor;
      uniform float uFogDensity;
      varying vec4 vUv;
      varying vec3 vWorldPos;

      float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123); }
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
        vec2 p = vWorldPos.xz;

        // Ultra-calm glassy horizontal Styx ripples matching Böcklin's 1883 painting stillness
        float r1 = sin(p.y * 1.8 - uTime * 0.85 + noise(p * 0.22) * 3.0);
        float r2 = sin(p.x * 0.45 + p.y * 3.2 + uTime * 0.65) * 0.4;
        float ripple = (r1 * 0.65 + r2 * 0.35);

        // Delicate oar wake around Charon's boat (-6.5, 24.5)
        float dBoat = length((p - vec2(-6.5, 24.5)) * vec2(0.7, 1.0));
        float boatWake = sin(dBoat * 4.5 - uTime * 1.9) * exp(-dBoat * 0.42) * smoothstep(0.5, 1.3, dBoat);

        // Crisp glassy reflection UV with very gentle horizontal shimmer
        vec4 uvProj = vUv;
        float distScale = clamp(length(cameraPosition - vWorldPos) * 0.014, 0.15, 1.4);
        uvProj.x += (ripple * 0.0038 + boatWake * 0.010) * uvProj.w * distScale;
        uvProj.y += (ripple * 0.0014 + boatWake * 0.004) * uvProj.w * distScale;

        vec3 refl = texture2DProj(tDiffuse, uvProj).rgb;

        vec3 N = normalize(vec3(ripple * 0.018 + boatWake * 0.035, 1.0, ripple * 0.025));
        vec3 V = normalize(cameraPosition - vWorldPos);
        float fresnel = pow(1.0 - max(dot(N, V), 0.0), 2.6);
        fresnel = clamp(0.52 + fresnel * 0.42, 0.52, 0.94);

        // Cool slate-blue / silver-grey Styx water base (NEVER pitch-black!)
        vec3 slateBase = vec3(0.16, 0.19, 0.26);

        // Subtle cool depth darkening directly beneath the cliffs & harbor water-gate
        float harborDark = smoothstep(22.0, 9.0, length(p - vec2(0.0, 12.0)));
        vec3 waterCol = mix(slateBase, refl * (0.94 - harborDark * 0.12), fresnel);

        // Delicate silvery glint along boat wake
        waterCol += vec3(0.18, 0.20, 0.24) * max(boatWake, 0.0) * 0.35;

        // Soft twilight horizon mist matching scene.fog
        float camDist = length(cameraPosition - vWorldPos);
        float fogF = 1.0 - exp(-uFogDensity * uFogDensity * camDist * camDist);
        waterCol = mix(waterCol, uFogColor, clamp(fogF, 0.0, 1.0));

        gl_FragColor = vec4(waterCol, 1.0);
      }
    `,
  };

  const reflector = new Reflector(geo, {
    clipBias: 0.003,
    textureWidth: reflectorSize,
    textureHeight: reflectorSize,
    color: 0x9ba5b8,
    shader: customShader,
  });
  reflector.rotation.x = -Math.PI / 2;
  reflector.position.y = 0.0;
  scene.add(reflector);

  const uniforms = (reflector.material as THREE.ShaderMaterial).uniforms;

  return {
    mesh: reflector,
    update(time: number) {
      if (uniforms.uTime) uniforms.uTime.value = time;
    },
  };
}
