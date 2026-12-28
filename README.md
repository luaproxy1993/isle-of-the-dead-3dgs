# 死亡岛 · Die Toteninsel (1883) — 360° 3D + 3DGS 可进入空间
# Isle of the Dead (1883) — Interactive 3D + 3D Gaussian Splatting World

**在线体验 / Live demo:** https://luaproxy1993.github.io/isle-of-the-dead-3dgs/

## 中文

基于阿诺德·勃克林 1883 年第三版《死亡岛》（柏林旧国家画廊）1:1 重建的可进入 360° 立体世界。
孤岛轮廓直接从原画抠出，经高精度 Image-to-3D 重建为 PBR 网格（约 26.4 万三角面），
再叠加约 30 万个油画笔触风格的 3D 高斯泼溅（3DGS），在浏览器中用 Three.js + WebGL2 实时渲染。
左右垂直双崖、右侧独立岩刃、崖壁凿刻方墓门、高耸丝柏、低矮石堤水门与摆渡小舟均对齐原作构图。

### 操作

- **360° 自由环绕**：鼠标拖动旋转，滚轮缩放。
- **第一人称进岛 (WASD)**：点击画面锁定视角或拖动旋转，`W A S D` 行走，`Shift` 疾走，`Tab` 切回环绕。
- **乘舟登岛导览**：自动沿渡船路线驶向岛上。
- **视角预设**：1883 经典构图、卡戎渡船、登岛石阶、柏树圣林中庭、墓室回廊高台、岛背悬崖 360°、空中鸟瞰。
- **渲染模式**：混合 3DGS + PBR、纯 3DGS 泼溅、PBR 立体网格、白模光影 Clay。
- **环境音**：可开关。

### 本地运行

```bash
npm install
npm run dev
```

构建与预览：

```bash
npm run build
npm run preview
```

标准 3DGS 点云文件：`public/assets/isle_of_the_dead_3dgs.ply`

## English

A walkable 360° reconstruction of Arnold Böcklin's 1883 (third version) *Isle of the Dead*,
built as a true volumetric 3D + 3D Gaussian Splatting world and rendered in real time with Three.js and WebGL2.
The island silhouette is extracted from the original painting and rebuilt as a PBR mesh (about 264k triangles),
combined with roughly 300k painterly 3D Gaussian splats. The twin vertical cliffs, the separate rock spire on the right,
the flat-carved tomb portals, the tall cypress grove, the low stone quay and the ferry boat follow the 1883 composition.

### Controls

- **Orbit**: drag to rotate, scroll to zoom.
- **First-person walk**: click to lock the pointer or drag to look, `W A S D` to move, `Shift` to run, `Tab` to return to orbit.
- **Boat voyage**: an automatic guided approach from the ferry to the island.
- **View presets**: 1883 classic composition, Charon's boat, landing steps, cypress courtyard, tomb colonnade terrace, rear cliffs 360°, aerial.
- **Render modes**: hybrid 3DGS + PBR, pure 3DGS splats, PBR mesh, clay / white model.
- **Ambient audio**: toggle on/off.

### Run locally

```bash
npm install
npm run dev
```

Standard 3DGS point cloud: `public/assets/isle_of_the_dead_3dgs.ply`
