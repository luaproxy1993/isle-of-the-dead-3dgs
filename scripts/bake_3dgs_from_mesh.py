#!/usr/bin/env python3
"""
Ultra-Fine Texture-Sampled Anisotropic 3D Gaussian Splatting (3DGS) Baker v3.
Samples ~250,000 oriented 3D Gaussian Splats across the high-detail 360° 3D island,
sampling real RGB colors directly from the 2K PBR albedo textures via triangle UVs!
"""

import math
import os
import struct
import sys
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_isle_3d_glb import build_scene

TEX_DIR = "/workspace/isle-of-the-dead-3d-world/public/assets/textures"
MAT_TEX = {
    0: "limestone_albedo.jpg",
    1: "ashlar_albedo.jpg",
    2: "cypress_foliage_albedo.jpg",
    3: "cypress_bark_albedo.jpg",
    4: "ivy_moss_albedo.jpg",
}

NODE_WEIGHTS = {
    "Cliffs_West": 1.05, "Cliffs_East": 1.05, "East_Ivy_Bastion": 1.35, "Cliffs_Back": 1.00,
    "Landing_Dock": 1.45, "Entrance_Stairs": 1.50,
    "Tomb_Colonnade_West": 1.60, "Tomb_Colonnade_East": 1.60,
    "Sanctuary_Courtyard": 1.20, "Stone_Arches": 1.45,
    "Cypress_Grove": 1.35, "Cypress_Trunks": 1.25,
    "Charon_Boat": 2.40, "Shrouded_Figure": 4.20, "Boatman": 2.80, "Coffin": 3.00,
    "Brazier_Bronze": 1.50, "Brazier_Embers": 2.20,
}
NODE_GROUP = {
    "Cypress_Grove": 1, "Charon_Boat": 2, "Shrouded_Figure": 2,
    "Boatman": 2, "Coffin": 2, "Brazier_Embers": 3,
}

def load_tex_map():
    loaded = {}
    for mid, fname in MAT_TEX.items():
        img = Image.open(os.path.join(TEX_DIR, fname)).convert("RGB")
        loaded[mid] = np.asarray(img, dtype=np.float32) / 255.0
    return loaded

def sample_texture(tex_arr, uvs):
    h, w, _ = tex_arr.shape
    u = np.mod(uvs[:, 0], 1.0)
    v = np.mod(1.0 - uvs[:, 1], 1.0)
    ix = np.clip((u * w).astype(np.int32), 0, w - 1)
    iy = np.clip((v * h).astype(np.int32), 0, h - 1)
    return tex_arr[iy, ix]

def normal_to_quat(normals):
    n = len(normals)
    q = np.zeros((n, 4), dtype=np.float32)
    mask_neg = normals[:, 2] < -0.999
    q[mask_neg] = np.array([0.0, 1.0, 0.0, 0.0], dtype=np.float32)
    m = ~mask_neg
    nm = normals[m]
    s = np.sqrt(np.maximum(1e-8, 2.0 * (1.0 + nm[:, 2])))
    q[m, 0] = 0.5 * s; q[m, 1] = -nm[:, 1] / s; q[m, 2] = nm[:, 0] / s
    return q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-8)

def bake_3dgs(target_splats=250000):
    rng = np.random.default_rng(188305)
    meshes, _ = build_scene()
    tex_map = load_tex_map()

    node_stats = []
    total_weighted_area = 0.0
    for m in meshes:
        pos = m["positions"]
        tris = m["indices"].reshape(-1, 3)
        areas = 0.5 * np.linalg.norm(np.cross(pos[tris[:, 1]] - pos[tris[:, 0]], pos[tris[:, 2]] - pos[tris[:, 0]]), axis=1)
        w = NODE_WEIGHTS.get(m["name"], 1.0)
        area_sum = float(areas.sum())
        w_area = area_sum * w
        total_weighted_area += w_area
        node_stats.append((m, tris, areas, area_sum, w_area))

    all_pos, all_nrm, all_scl, all_col, all_meta = [], [], [], [], []

    for m, tris, areas, area_sum, w_area in node_stats:
        name = m["name"]
        mat_id = m["material"]
        n_splats = max(200, int(round(target_splats * (w_area / total_weighted_area))))
        probs = areas / np.maximum(areas.sum(), 1e-12)
        t_sel = tris[rng.choice(len(tris), size=n_splats, p=probs)]
        pos, nrm, uv, col = m["positions"], m["normals"], m["uvs"], m["colors"]

        r1 = np.sqrt(rng.random(n_splats, dtype=np.float32))
        r2 = rng.random(n_splats, dtype=np.float32)
        w0, w1, w2 = (1.0 - r1)[:, None], (r1 * (1.0 - r2))[:, None], (r1 * r2)[:, None]

        p = w0 * pos[t_sel[:, 0]] + w1 * pos[t_sel[:, 1]] + w2 * pos[t_sel[:, 2]]
        n = w0 * nrm[t_sel[:, 0]] + w1 * nrm[t_sel[:, 1]] + w2 * nrm[t_sel[:, 2]]
        n = np.divide(n, np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-6))
        u_interp = w0 * uv[t_sel[:, 0]] + w1 * uv[t_sel[:, 1]] + w2 * uv[t_sel[:, 2]]
        c_vert = w0 * col[t_sel[:, 0]] + w1 * col[t_sel[:, 1]] + w2 * col[t_sel[:, 2]]

        # Sample real 2K PBR albedo texture and multiply by baked vertex AO/tint!
        if mat_id in tex_map:
            c = np.clip(sample_texture(tex_map[mat_id], u_interp) * c_vert, 0.02, 0.99)
        else:
            c = np.clip(c_vert, 0.02, 0.99)

        gid = NODE_GROUP.get(name, 0)
        # Tight surface-area-adaptive radius: r ~ 1.35 * sqrt(area / n_splats) -> zero holes, zero polka-dots!
        avg_spacing = math.sqrt(max(area_sum, 0.01) / max(n_splats, 1))

        if gid == 1:
            p += n * rng.uniform(-0.07, 0.10, size=(n_splats, 1)).astype(np.float32)
            sx = avg_spacing * rng.uniform(1.15, 1.65, size=n_splats).astype(np.float32)
            sy = avg_spacing * rng.uniform(1.55, 2.25, size=n_splats).astype(np.float32)
            op = rng.uniform(0.80, 0.94, size=n_splats).astype(np.float32)
        elif gid == 2:
            p += n * 0.006
            sx = avg_spacing * rng.uniform(1.05, 1.45, size=n_splats).astype(np.float32)
            sy = avg_spacing * rng.uniform(1.15, 1.60, size=n_splats).astype(np.float32)
            op = rng.uniform(0.86, 0.96, size=n_splats).astype(np.float32)
        elif gid == 3:
            p += n * 0.02
            sx = avg_spacing * rng.uniform(1.2, 1.7, size=n_splats).astype(np.float32)
            sy = sx.copy()
            op = rng.uniform(0.88, 0.98, size=n_splats).astype(np.float32)
        else:
            p += n * rng.uniform(0.005, 0.016, size=(n_splats, 1)).astype(np.float32)
            sx = avg_spacing * rng.uniform(1.25, 1.75, size=n_splats).astype(np.float32)
            sy = avg_spacing * rng.uniform(0.95, 1.40, size=n_splats).astype(np.float32)
            op = rng.uniform(0.78, 0.93, size=n_splats).astype(np.float32)

        sx = np.clip(sx, 0.020, 0.24)
        sy = np.clip(sy, 0.020, 0.26)
        meta = (float(gid) * 2.0 + np.clip(op, 0.1, 0.99)).astype(np.float32)

        all_pos.append(p.astype(np.float32)); all_nrm.append(n.astype(np.float32))
        all_scl.append(np.stack([sx, sy], axis=1).astype(np.float32))
        all_col.append(c.astype(np.float32)); all_meta.append(meta)

    pos = np.vstack(all_pos); nrm = np.vstack(all_nrm); scl = np.vstack(all_scl)
    col = np.vstack(all_col); meta = np.concatenate(all_meta)
    perm = rng.permutation(len(pos))
    pos, nrm, scl, col, meta = pos[perm], nrm[perm], scl[perm], col[perm], meta[perm]
    total = len(pos)

    out_bin = "/workspace/isle-of-the-dead-3d-world/public/assets/isle_3dgs.bin"
    packed = np.column_stack([pos, nrm, scl, col, meta]).astype(np.float32)
    with open(out_bin, "wb") as f:
        f.write(struct.pack("<I", total)); f.write(packed.tobytes())

    out_ply = "/workspace/isle-of-the-dead-3d-world/public/assets/isle_of_the_dead_3dgs.ply"
    SH_C0 = 0.28209479177387814
    f_dc = (col - 0.5) / SH_C0
    op_val = np.clip(meta - np.floor(meta / 2.0) * 2.0, 0.05, 0.995)
    logit_op = np.log(op_val / (1.0 - op_val)).astype(np.float32)
    log_sx = np.log(np.maximum(scl[:, 0], 1e-4)).astype(np.float32)
    log_sy = np.log(np.maximum(scl[:, 1], 1e-4)).astype(np.float32)
    log_sz = np.log(np.maximum(scl[:, 0] * 0.22, 1e-4)).astype(np.float32)
    quats = normal_to_quat(nrm)

    header = (
        "ply\nformat binary_little_endian 1.0\n"
        f"element vertex {total}\n"
        "property float x\nproperty float y\nproperty float z\n"
        "property float nx\nproperty float ny\nproperty float nz\n"
        "property float f_dc_0\nproperty float f_dc_1\nproperty float f_dc_2\n"
        "property float opacity\n"
        "property float scale_0\nproperty float scale_1\nproperty float scale_2\n"
        "property float rot_0\nproperty float rot_1\nproperty float rot_2\nproperty float rot_3\n"
        "end_header\n"
    ).encode("ascii")

    ply_data = np.column_stack([pos, nrm, f_dc, logit_op[:, None], log_sx[:, None], log_sy[:, None], log_sz[:, None], quats]).astype(np.float32)
    with open(out_ply, "wb") as f:
        f.write(header); f.write(ply_data.tobytes())

    print(f"Baked {total:,} ultra-fine texture-sampled anisotropic 3D Gaussian Splats ({os.path.getsize(out_bin)/1024/1024:.2f} MB bin, {os.path.getsize(out_ply)/1024/1024:.2f} MB ply)")

if __name__ == "__main__":
    bake_3dgs(250000)
