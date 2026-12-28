
import os, json, struct, io, math
import numpy as np
from PIL import Image

ROOT = "/workspace/isle-of-the-dead-3d-world"
ASSETS = os.path.join(ROOT, "public/assets")

def load_glb_mesh(glb_path):
    with open(glb_path, "rb") as f:
        data = f.read()
    jlen, _ = struct.unpack_from("<II", data, 12)
    gltf = json.loads(data[20:20+jlen])
    bin_off = 20 + jlen
    blen, _ = struct.unpack_from("<II", data, bin_off)
    buf = data[bin_off+8:bin_off+8+blen]

    def read_acc(acc_idx):
        acc = gltf["accessors"][acc_idx]
        bv = gltf["bufferViews"][acc["bufferView"]]
        off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        comp_map = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
        num_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
        dt = comp_map[acc["componentType"]]
        nc = num_map[acc["type"]]
        arr = np.frombuffer(buf, dtype=dt, count=acc["count"] * nc, offset=off)
        return arr.reshape(-1, nc) if nc > 1 else arr

    prim = gltf["meshes"][0]["primitives"][0]
    pos = read_acc(prim["attributes"]["POSITION"]).astype(np.float32)
    nodes = gltf.get("nodes", [])
    if nodes and "matrix" in nodes[0]:
        M = np.array(nodes[0]["matrix"], dtype=np.float32).reshape(4, 4).T
        pos = (pos @ M[:3, :3].T + M[:3, 3]).astype(np.float32)
    uv = read_acc(prim["attributes"]["TEXCOORD_0"]).astype(np.float32)
    idx = read_acc(prim["indices"]).astype(np.int32).reshape(-1, 3)

    # Load baseColorTexture image (img 0)
    mat = gltf["materials"][0]
    tex_idx = mat["pbrMetallicRoughness"]["baseColorTexture"]["index"]
    img_idx = gltf["textures"][tex_idx]["source"]
    ibv = gltf["bufferViews"][gltf["images"][img_idx]["bufferView"]]
    raw_img = buf[ibv.get("byteOffset", 0):ibv.get("byteOffset", 0) + ibv["byteLength"]]
    albedo = np.asarray(Image.open(io.BytesIO(raw_img)).convert("RGB"), dtype=np.float32) / 255.0
    return pos, uv, idx, albedo

def transform_pts(pos, scale, rot_y, offset):
    c, s = math.cos(rot_y), math.sin(rot_y)
    p = pos * scale
    x = p[:, 0] * c + p[:, 2] * s + offset[0]
    y = p[:, 1] + offset[1]
    z = -p[:, 0] * s + p[:, 2] * c + offset[2]
    return np.stack([x, y, z], axis=1).astype(np.float32)

def sample_splats(pos, uv, idx, albedo, count, rng):
    v0 = pos[idx[:, 0]]
    v1 = pos[idx[:, 1]]
    v2 = pos[idx[:, 2]]
    e1 = v1 - v0
    e2 = v2 - v0
    cross = np.cross(e1, e2)
    areas = 0.5 * np.linalg.norm(cross, axis=1)
    valid = areas > 1e-8
    v0, v1, v2, cross, areas = v0[valid], v1[valid], v2[valid], cross[valid], areas[valid]
    idx_v = idx[valid]
    nrm = cross / np.maximum(np.linalg.norm(cross, axis=1, keepdims=True), 1e-8)

    probs = areas / areas.sum()
    tri_ids = rng.choice(len(areas), size=count, p=probs)

    r1 = np.sqrt(rng.random(count, dtype=np.float32))
    r2 = rng.random(count, dtype=np.float32)
    w0 = (1.0 - r1)[:, None]
    w1 = (r1 * (1.0 - r2))[:, None]
    w2 = (r1 * r2)[:, None]

    pts = w0 * v0[tri_ids] + w1 * v1[tri_ids] + w2 * v2[tri_ids]
    n = nrm[tri_ids]

    # Sample 2K PBR albedo texture at exact interpolated UV
    uv0 = uv[idx_v[tri_ids, 0]]
    uv1 = uv[idx_v[tri_ids, 1]]
    uv2 = uv[idx_v[tri_ids, 2]]
    su = np.mod((w0 * uv0 + w1 * uv1 + w2 * uv2)[:, 0], 1.0)
    sv = np.mod((w0 * uv0 + w1 * uv1 + w2 * uv2)[:, 1], 1.0)
    H, W = albedo.shape[:2]
    px = np.clip((su * (W - 1)).astype(np.int32), 0, W - 1)
    py = np.clip((sv * (H - 1)).astype(np.int32), 0, H - 1)
    col = albedo[py, px]

    # Area-adaptive tight splat radius so splats form a lush continuous volumetric oil cloud!
    mean_area = float(areas.sum()) / float(count)
    base_r = math.sqrt(mean_area / math.pi) * 1.65
    jitter = rng.uniform(0.82, 1.25, size=count).astype(np.float32)
    sx = np.clip(base_r * jitter, 0.028, 0.24).astype(np.float32)
    sy = np.clip(base_r * jitter * rng.uniform(0.90, 1.18, size=count).astype(np.float32), 0.028, 0.26).astype(np.float32)
    op = rng.uniform(0.86, 0.98, size=count).astype(np.float32)
    return pts, n, col, sx, sy, op

rng = np.random.default_rng(1883)

# Island transform: scale=58.0, rotY=-pi/2, offset=(0, 13.53, 0)
i_pos, i_uv, i_idx, i_alb = load_glb_mesh(os.path.join(ASSETS, "fal_island_opt.glb"))
i_pos_w = transform_pts(i_pos, 60.0, -math.pi * 0.5, (0.0, 13.82, 0.0))

# Boat transform: scale=9.2, rotY=+pi/2 + 0.32, offset=(-4.2, 1.20, 26.5)
b_pos, b_uv, b_idx, b_alb = load_glb_mesh(os.path.join(ASSETS, "fal_boat_opt.glb"))
b_pos_w = transform_pts(b_pos, 7.4, math.pi * 0.5 + 0.18, (-6.5, 0.93, 24.5))

print("Island world bbox:", i_pos_w.min(axis=0).round(2).tolist(), "->", i_pos_w.max(axis=0).round(2).tolist())
print("Boat   world bbox:", b_pos_w.min(axis=0).round(2).tolist(), "->", b_pos_w.max(axis=0).round(2).tolist())

# Compute real walkable floor height along z from +22 down to -10 (x in [-6, +6])
for zc in [20, 16, 12, 8, 4, 0, -4, -8]:
    m = (np.abs(i_pos_w[:, 0]) < 4.0) & (np.abs(i_pos_w[:, 2] - zc) < 2.0)
    if np.any(m):
        ys = i_pos_w[m, 1]
        print(f"  walk corridor z={zc:+3d}: y_p10={np.percentile(ys,10):.2f}, y_p25={np.percentile(ys,25):.2f}, y_med={np.median(ys):.2f}")

s_i = sample_splats(i_pos_w, i_uv, i_idx, i_alb, 265000, rng)
s_b = sample_splats(b_pos_w, b_uv, b_idx, b_alb, 35000, rng)

pts = np.concatenate([s_i[0], s_b[0]], axis=0)
nrm = np.concatenate([s_i[1], s_b[1]], axis=0)
col = np.concatenate([s_i[2], s_b[2]], axis=0)
sx  = np.concatenate([s_i[3], s_b[3]], axis=0)
sy  = np.concatenate([s_i[4], s_b[4]], axis=0)
op  = np.concatenate([s_i[5], s_b[5]], axis=0)

N = len(pts)
# Write compact binary format expected by src/splatRenderer.ts:
# Header: 16 bytes -> magic "3DGS", uint32 count, uint32 version=1, uint32 stride=48
# Per splat (12 float32 = 48 bytes): px,py,pz, nx,ny,nz, r,g,b, sx,sy,op
# Wait - let's check exact binary format of src/splatRenderer.ts!
gid = np.zeros(N, dtype=np.float32)
gid[265000:] = 2.0  # Charon's boat gently bobs on the Styx!
meta = gid * 2.0 + np.clip(op, 0.1, 0.99)

packed = np.empty((N, 12), dtype=np.float32)
packed[:, 0:3] = pts
packed[:, 3:6] = nrm
packed[:, 6]   = sx
packed[:, 7]   = sy
packed[:, 8:11] = col
packed[:, 11]  = meta

bin_path = os.path.join(ASSETS, "isle_3dgs.bin")
with open(bin_path, "wb") as f:
    f.write(struct.pack("<I", N))
    f.write(packed.tobytes())

# Also export standard binary little-endian 3DGS .ply
ply_path = os.path.join(ASSETS, "isle_of_the_dead_3dgs.ply")
C0 = 0.28209479177387814
f_dc = (col - 0.5) / C0
sc_z = np.maximum(np.minimum(sx, sy) * 0.25, 0.008)
ply_dtype = np.dtype([
    ("x", "<f4"), ("y", "<f4"), ("z", "<f4"),
    ("nx", "<f4"), ("ny", "<f4"), ("nz", "<f4"),
    ("f_dc_0", "<f4"), ("f_dc_1", "<f4"), ("f_dc_2", "<f4"),
    ("opacity", "<f4"),
    ("scale_0", "<f4"), ("scale_1", "<f4"), ("scale_2", "<f4"),
    ("rot_0", "<f4"), ("rot_1", "<f4"), ("rot_2", "<f4"), ("rot_3", "<f4"),
])
ply_arr = np.empty(N, dtype=ply_dtype)
ply_arr["x"], ply_arr["y"], ply_arr["z"] = pts[:, 0], pts[:, 1], pts[:, 2]
ply_arr["nx"], ply_arr["ny"], ply_arr["nz"] = nrm[:, 0], nrm[:, 1], nrm[:, 2]
ply_arr["f_dc_0"], ply_arr["f_dc_1"], ply_arr["f_dc_2"] = f_dc[:, 0], f_dc[:, 1], f_dc[:, 2]
ply_arr["opacity"] = np.log(np.clip(op, 0.01, 0.99) / (1.0 - np.clip(op, 0.01, 0.99)))
ply_arr["scale_0"] = np.log(np.maximum(sx, 1e-4))
ply_arr["scale_1"] = np.log(np.maximum(sy, 1e-4))
ply_arr["scale_2"] = np.log(np.maximum(sc_z, 1e-4))
ply_arr["rot_0"], ply_arr["rot_1"], ply_arr["rot_2"], ply_arr["rot_3"] = 1.0, 0.0, 0.0, 0.0

header = (
    "ply\nformat binary_little_endian 1.0\n"
    f"element vertex {N}\n"
    "property float x\nproperty float y\nproperty float z\n"
    "property float nx\nproperty float ny\nproperty float nz\n"
    "property float f_dc_0\nproperty float f_dc_1\nproperty float f_dc_2\n"
    "property float opacity\n"
    "property float scale_0\nproperty float scale_1\nproperty float scale_2\n"
    "property float rot_0\nproperty float rot_1\nproperty float rot_2\nproperty float rot_3\n"
    "end_header\n"
)
with open(ply_path, "wb") as f:
    f.write(header.encode("ascii"))
    f.write(ply_arr.tobytes())

print(f"Baked {N:,} Fal PBR-sampled 3DGS splats -> {bin_path} ({os.path.getsize(bin_path)/1e6:.2f} MB), {ply_path} ({os.path.getsize(ply_path)/1e6:.2f} MB)")
