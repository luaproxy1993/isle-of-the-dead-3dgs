
import os, json, struct, io
import numpy as np
from PIL import Image

ROOT = "/workspace/isle-of-the-dead-3d-world"
FAL_DIR = os.path.join(ROOT, "fal_assets")
OUT_ASSETS = os.path.join(ROOT, "public/assets")

# ------------------------------------------------------------------
# 1. Process Fal Oil-Painted Skybox -> seamless 2048x1024 equirect
#    Three.js equirectUv: u = atan(z, x)/(2*pi) + 0.5
#    Looking along -Z (from +Z hero camera): dir = (0, 0, -1) -> u = 0.25!
#    Let's verify: previously in generate_1883_textures.py, phi = (u - 0.5)*2*pi,
#    dx = cos(phi), dz = sin(phi), so dz = -1 is at phi = -pi/2 -> u = 0.25!
#    In sky_raw.jpg, the luminous golden break is at u = 0.50 (center).
#    So rolling left by 25% of width puts the golden break at u = 0.25 (-Z)!
# ------------------------------------------------------------------
sky_img = Image.open(os.path.join(FAL_DIR, "sky_raw.jpg")).convert("RGB")
sky_img = sky_img.resize((2048, 1024), Image.Resampling.LANCZOS)
arr = np.asarray(sky_img, dtype=np.float32)

# Make left/right edges seamlessly tileable by mirroring a 128px feathered blend at the wrap boundary
blend_w = 160
left = arr[:, :blend_w, :].copy()
right = arr[:, -blend_w:, :].copy()
t = np.linspace(0.0, 1.0, blend_w, dtype=np.float32)[None, :, None]
smooth = 0.5 - 0.5 * np.cos(np.pi * t)
# Blend boundary smoothly without destroying center golden glow
mid_edge = 0.5 * (left[:, :1, :] + right[:, -1:, :])
arr[:, :blend_w, :] = left * smooth + right[:, ::-1, :] * (1.0 - smooth) * 0.5 + left * (1.0 - smooth) * 0.5
# Exact wrap crossfade: shift by half, blend seam at center, shift back
rolled_half = np.roll(arr, 1024, axis=1)
# Seam is now at x=1024; feather over +/- 80px using mirrored edge tones
w_f = 96
s_l = rolled_half[:, 1024 - w_f:1024, :].copy()
s_r = rolled_half[:, 1024:1024 + w_f, :].copy()
alpha = np.linspace(0.0, 1.0, w_f, dtype=np.float32)[None, :, None]
# Smoothly match pixel 1023 and 1024
diff = (s_r[:, 0:1, :] - s_l[:, -1:, :]) * 0.5
rolled_half[:, 1024 - w_f:1024, :] += diff * (alpha ** 1.5)
rolled_half[:, 1024:1024 + w_f, :] -= diff * ((1.0 - alpha) ** 1.5)
arr_seamless = np.roll(rolled_half, -1024, axis=1)

# Now roll so center (x=1024, u=0.50) moves to x=512 (u=0.25, exact -Z direction!)
arr_aligned = np.roll(arr_seamless, -512, axis=1)
arr_aligned = np.clip(arr_aligned, 0, 255).astype(np.uint8)
sky_out = os.path.join(OUT_ASSETS, "sky_1883_equirect.jpg")
Image.fromarray(arr_aligned).save(sky_out, quality=94, optimize=True)
print(f"Saved seamless aligned 1883 oil skybox: {sky_out} ({os.path.getsize(sky_out)/1024:.0f} KB)")

# ------------------------------------------------------------------
# 2. Inspect & optimize fal_island.glb and fal_boat.glb
#    Re-encode embedded 4K PNG textures -> crisp 2K JPEG/PNG so WebGL
#    loads fast (~4-8 MB) while keeping every single sculpted triangle!
# ------------------------------------------------------------------
def inspect_and_optimize_glb(src_path, dst_path, max_tex=2048):
    with open(src_path, "rb") as f:
        data = f.read()
    magic, ver, length = struct.unpack_from("<4sII", data, 0)
    jlen, jtype = struct.unpack_from("<II", data, 12)
    gltf = json.loads(data[20:20+jlen])
    bin_off = 20 + jlen
    blen, btype = struct.unpack_from("<II", data, bin_off)
    buf = data[bin_off+8:bin_off+8+blen]

    print(f"\n=== Inspecting {os.path.basename(src_path)} ===")
    print("Materials:", json.dumps(gltf.get("materials", []), indent=2)[:800])

    # Identify which image index is used as normalTexture vs baseColor vs metallicRoughness
    normal_imgs = set()
    for mat in gltf.get("materials", []):
        nt = mat.get("normalTexture")
        if nt is not None:
            tex = gltf["textures"][nt["index"]]
            normal_imgs.add(tex["source"])

    # Rebuild binary buffer replacing image bufferViews with optimized 2K images
    new_chunks = []
    new_bvs = []
    img_bv_set = {img["bufferView"] for img in gltf.get("images", []) if "bufferView" in img}
    img_by_bv = {img["bufferView"]: idx for idx, img in enumerate(gltf.get("images", [])) if "bufferView" in img}

    offset = 0
    for bv_idx, bv in enumerate(gltf["bufferViews"]):
        b_off = bv.get("byteOffset", 0)
        b_len = bv["byteLength"]
        raw = buf[b_off:b_off+b_len]

        if bv_idx in img_bv_set:
            img_idx = img_by_bv[bv_idx]
            im = Image.open(io.BytesIO(raw))
            orig_size = im.size
            if max(im.size) > max_tex:
                im = im.resize((max_tex, max_tex), Image.Resampling.LANCZOS)
            out_bio = io.BytesIO()
            if img_idx in normal_imgs:
                im.convert("RGB").save(out_bio, format="JPEG", quality=95, subsampling=0)
                gltf["images"][img_idx]["mimeType"] = "image/jpeg"
            else:
                im.convert("RGB").save(out_bio, format="JPEG", quality=92)
                gltf["images"][img_idx]["mimeType"] = "image/jpeg"
            raw = out_bio.getvalue()
            print(f"  img[{img_idx}] ({'normal' if img_idx in normal_imgs else 'color/pbr'}): {orig_size} {b_len/1024:.0f}KB -> {im.size} {len(raw)/1024:.0f}KB")

        pad = (4 - (len(raw) % 4)) % 4
        nbv = dict(bv)
        nbv["byteOffset"] = offset
        nbv["byteLength"] = len(raw)
        new_bvs.append(nbv)
        new_chunks.append(raw + b"\x00" * pad)
        offset += len(raw) + pad

    gltf["bufferViews"] = new_bvs
    gltf["buffers"][0]["byteLength"] = offset

    # Also compute vertex spatial stats (where is front/open low ground?)
    prim = gltf["meshes"][0]["primitives"][0]
    pa = gltf["accessors"][prim["attributes"]["POSITION"]]
    pbv = gltf["bufferViews"][pa["bufferView"]]
    p_off = pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
    bin_bytes = b"".join(new_chunks)
    pos = np.frombuffer(bin_bytes, dtype=np.float32, count=pa["count"]*3, offset=p_off).reshape(-1, 3)
    # Check mean Y in 4 quadrants (+Z, -Z, +X, -X) to find open staircase direction!
    for label, mask in [
        ("+Z front", pos[:, 2] > 0.15),
        ("-Z back",  pos[:, 2] < -0.15),
        ("+X right", pos[:, 0] > 0.15),
        ("-X left",  pos[:, 0] < -0.15),
        ("center",   (np.abs(pos[:, 0]) < 0.15) & (np.abs(pos[:, 2]) < 0.15)),
    ]:
        if np.any(mask):
            ys = pos[mask, 1]
            print(f"  region {label:9s}: count={mask.sum():6d}, y_min={ys.min():+.3f}, y_p25={np.percentile(ys,25):+.3f}, y_med={np.median(ys):+.3f}, y_max={ys.max():+.3f}")

    jbytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    jpad = (4 - (len(jbytes) % 4)) % 4
    jbytes += b" " * jpad
    total_len = 12 + 8 + len(jbytes) + 8 + len(bin_bytes)
    with open(dst_path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, total_len))
        f.write(struct.pack("<II", len(jbytes), 0x4E4F534A))
        f.write(jbytes)
        f.write(struct.pack("<II", len(bin_bytes), 0x004E4942))
        f.write(bin_bytes)
    print(f"Saved optimized GLB: {dst_path} ({os.path.getsize(dst_path)/1e6:.2f} MB)")

inspect_and_optimize_glb(
    os.path.join(FAL_DIR, "fal_island.glb"),
    os.path.join(OUT_ASSETS, "fal_island_opt.glb"),
    max_tex=2048
)
inspect_and_optimize_glb(
    os.path.join(FAL_DIR, "fal_boat.glb"),
    os.path.join(OUT_ASSETS, "fal_boat_opt.glb"),
    max_tex=2048
)
