import * as THREE from "three";

export interface EnvironmentRig {
  sunLight: THREE.DirectionalLight;
  hemiLight: THREE.HemisphereLight;
  brazierLights: THREE.PointLight[];
  update: (time: number) => void;
}

export async function createEnvironment(
  scene: THREE.Scene,
  renderer: THREE.WebGLRenderer,
  shadowMapSize = 4096
): Promise<EnvironmentRig> {
  // Load 2048x1024 painterly 1883 Böcklin 360° equirectangular twilight sky
  const texLoader = new THREE.TextureLoader();
  const skyTex = await texLoader.loadAsync("./assets/sky_1883_equirect.jpg");
  skyTex.colorSpace = THREE.SRGBColorSpace;
  skyTex.mapping = THREE.EquirectangularReflectionMapping;
  skyTex.minFilter = THREE.LinearFilter;
  skyTex.magFilter = THREE.LinearFilter;

  scene.background = skyTex;

  // Generate physically coherent PMREM IBL directly from the 1883 twilight sky!
  const pmrem = new THREE.PMREMGenerator(renderer);
  pmrem.compileEquirectangularShader();
  const envRT = pmrem.fromEquirectangular(skyTex);
  scene.environment = envRT.texture;
  scene.environmentIntensity = 1.05;
  pmrem.dispose();

  // Subtle far-horizon twilight mist (keeps island crisp while melting distant sea into storm clouds)
  scene.fog = new THREE.FogExp2(0x7c8498, 0.0032);

  // Böcklin 1883 chiaroscuro golden-amber key sun (illuminates west/east cliff faces, dock & white figure)
  const sunLight = new THREE.DirectionalLight(0xf3ece2, 2.35);
  sunLight.position.set(-34, 21, 40);
  sunLight.castShadow = true;
  sunLight.shadow.mapSize.set(shadowMapSize, shadowMapSize);
  sunLight.shadow.camera.near = 6;
  sunLight.shadow.camera.far = 140;
  const d = 44;
  sunLight.shadow.camera.left = -d;
  sunLight.shadow.camera.right = d;
  sunLight.shadow.camera.top = d;
  sunLight.shadow.camera.bottom = -d;
  sunLight.shadow.bias = -0.00035;
  sunLight.shadow.normalBias = 0.04;
  scene.add(sunLight);

  // Cool steel-indigo sky fill + warm front-right twilight bounce so pale limestone cliffs glow like Böcklin's 1883 oil!
  const hemiLight = new THREE.HemisphereLight(0x98a8cc, 0x3a3d48, 1.25);
  scene.add(hemiLight);

  const frontFill = new THREE.DirectionalLight(0xe4e2e6, 0.90);
  frontFill.position.set(24, 18, 54);
  frontFill.castShadow = false;
  scene.add(frontFill);

  // Warm sanctuary funerary tripod brazier practicals
  const brazierCoords: [number, number, number][] = [];
  const brazierLights: THREE.PointLight[] = brazierCoords.map(([x, y, z]) => {
    const pt = new THREE.PointLight(0xff9c42, 7.2, 14.0, 2.0);
    pt.position.set(x, y, z);
    scene.add(pt);
    return pt;
  });

  // Soft layered volumetric flame glow sprites above each brazier
  const glowCanvas = document.createElement("canvas");
  glowCanvas.width = 128;
  glowCanvas.height = 128;
  const gctx = glowCanvas.getContext("2d")!;
  const grad = gctx.createRadialGradient(64, 68, 4, 64, 64, 60);
  grad.addColorStop(0.0, "rgba(255, 244, 196, 0.95)");
  grad.addColorStop(0.28, "rgba(255, 168, 66, 0.65)");
  grad.addColorStop(0.65, "rgba(210, 88, 22, 0.18)");
  grad.addColorStop(1.0, "rgba(0, 0, 0, 0.0)");
  gctx.fillStyle = grad;
  gctx.fillRect(0, 0, 128, 128);
  const glowTex = new THREE.CanvasTexture(glowCanvas);
  glowTex.colorSpace = THREE.SRGBColorSpace;

  const flameSprites: THREE.Sprite[] = brazierCoords.map(([x, y, z]) => {
    const smat = new THREE.SpriteMaterial({
      map: glowTex,
      transparent: true,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      opacity: 0.72,
    });
    const sp = new THREE.Sprite(smat);
    sp.position.set(x, y + 0.12, z);
    sp.scale.set(1.15, 1.35, 1.0);
    scene.add(sp);
    return sp;
  });

  return {
    sunLight,
    hemiLight,
    brazierLights,
    update(time: number) {
      for (let i = 0; i < brazierLights.length; i++) {
        const flick = 1.0 + 0.10 * Math.sin(time * 5.2 + i * 2.1) + 0.06 * Math.cos(time * 8.7 + i * 3.7);
        brazierLights[i].intensity = 7.2 * flick;
        flameSprites[i].scale.set(1.10 * (0.94 + 0.08 * flick), 1.32 * (0.92 + 0.12 * flick), 1.0);
      }
    },
  };
}
