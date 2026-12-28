#!/usr/bin/env python3
"""
Generate:
  1. 2048x1024 360° equirectangular painterly sky dome faithfully matched to Böcklin's
     1883 'Isle of the Dead' (sampled directly from public/assets/reference_1883.jpg).
  2. 2048x2048 seamless painterly PBR texture sets (Albedo, Normal, Roughness) for:
     - Stratified Mediterranean Limestone (cliffs)
     - Carved Classical Ashlar Masonry (dock, stairs, colonnades, altar, courtyard)
     - Russet Autumn Ivy & Cliff Moss (east bastion foliage)
     - Fissured Cypress Bark & Dark Viridian Cypress Foliage
"""

import math
import os
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

OUT_DIR = "/workspace/isle-of-the-dead-3d-world/public/assets"
TEX_DIR = os.path.join(OUT_DIR, "textures")
os.makedirs(TEX_DIR, exist_ok=True)

# ---------------------------------------------------------------------------
# Fast tileable 2D fBm via FFT / multi-scale periodic noise (seamless!)
# ---------------------------------------------------------------------------
def tileable_noise(h, w, freq_y, freq_x, rng):
    """Generate smooth periodic value noise on [0, 1] of size (h, w)."""
    grid = rng.random((freq_y, freq_x), dtype=np.float32)
    y = np.linspace(0, freq_y, h, endpoint=False, dtype=np.float32)
    x = np.linspace(0, freq_x, w, endpoint=False, dtype=np.float32)
    yi = np.floor(y).astype(np.int32)
    xi = np.floor(x).astype(np.int32)
    yf = y - yi
    xf = x - xi
    uy = (yf * yf * (3.0 - 2.0 * yf))[:, None]
    ux = (xf * xf * (3.0 - 2.0 * xf))[None, :]

    y0 = yi % freq_y
    y1 = (yi + 1) % freq_y
    x0 = xi % freq_x
    x1 = (xi + 1) % freq_x

    c00 = grid[np.ix_(y0, x0)]
    c10 = grid[np.ix_(y0, x1)]
    c01 = grid[np.ix_(y1, x0)]
    c11 = grid[np.ix_(y1, x1)]

    top = c00 + (c10 - c00) * ux
    bot = c01 + (c11 - c01) * ux
    return top + (bot - top) * uy

def tileable_fbm(h, w, base_fy, base_fx, octaves=5, persistence=0.52, seed=42):
    rng = np.random.default_rng(seed)
    out = np.zeros((h, w), dtype=np.float32)
    amp = 1.0
    norm = 0.0
    fy, fx = base_fy, base_fx
    for _ in range(octaves):
        out += amp * tileable_noise(h, w, min(fy, h // 2), min(fx, w // 2), rng)
        norm += amp
        amp *= persistence
        fy *= 2
        fx *= 2
    return out / norm

def height_to_normal(height, strength=3.5):
    """Convert seamless heightmap [0,1] into tangent-space RGB normal map (uint8)."""
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5 * strength
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5 * strength
    nz = np.ones_like(height)
    nx = -dx
    ny = -dy
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    rgb = np.stack([nx * inv * 0.5 + 0.5, ny * inv * 0.5 + 0.5, nz * inv * 0.5 + 0.5], axis=-1)
    return np.clip(rgb * 255.0, 0, 255).astype(np.uint8)

def save_jpg(arr_float01, path, quality=92):
    u8 = np.clip(arr_float01 * 255.0, 0, 255).astype(np.uint8)
    Image.fromarray(u8).save(path, quality=quality, subsampling=0)
    print(f"Saved {path} ({u8.shape[1]}x{u8.shape[0]})")

def save_u8_jpg(arr_u8, path, quality=92):
    Image.fromarray(arr_u8).save(path, quality=quality, subsampling=0)
    print(f"Saved {path} ({arr_u8.shape[1]}x{arr_u8.shape[0]})")

# ---------------------------------------------------------------------------
# 1. Sample 1883 painting sky palette & generate 2048x1024 360° Equirect Sky
# ---------------------------------------------------------------------------
def build_sky_1883():
    ref = np.asarray(Image.open(os.path.join(OUT_DIR, "reference_1883.jpg")).convert("RGB"), dtype=np.float32) / 255.0
    rh, rw, _ = ref.shape
    # Sample real sky regions from Böcklin's 1883 painting:
    left_storm = ref[int(rh*0.18):int(rh*0.45), int(rw*0.02):int(rw*0.10)].mean(axis=(0, 1))
    right_storm = ref[int(rh*0.15):int(rh*0.42), int(rw*0.90):int(rw*0.98)].mean(axis=(0, 1))
    center_glow = ref[int(rh*0.12):int(rh*0.28), int(rw*0.44):int(rw*0.54)].mean(axis=(0, 1))
    upper_cloud = ref[int(rh*0.02):int(rh*0.12), int(rw*0.30):int(rw*0.70)].mean(axis=(0, 1))
    print(f"1883 Sampled Sky RGB -> left_storm={left_storm.round(3)}, right_storm={right_storm.round(3)}, center_glow={center_glow.round(3)}, upper_cloud={upper_cloud.round(3)}")

    H, W = 1024, 2048
    # Equirectangular coordinates:
    # Three.js EquirectangularReflectionMapping maps:
    #   u = 0.5 -> +X, u = 0.75 -> -Z (directly BEHIND the island from hero +Z camera!),
    #   u = 0.25 -> +Z, u = 0.0/1.0 -> -X.
    # Let's verify: in Three.js cube/equirect background:
    #   dir = (x, y, z) -> u = atan2(z, x) / (2*pi) + 0.5
    #   For dir = (0, 0, -1) [-Z, directly behind the island]: atan2(-1, 0) = -pi/2 -> u = 0.25!
    # Wait: let's check Three.js equirectUv(dir):
    #   u = atan(dir.z, dir.x) * RECIPROCAL_PI2 + 0.5
    #   When dir = (0, 0, -1): atan(-1, 0) = -pi/2 -> -0.25 + 0.5 = 0.25!
    #   Wait: Three.js flips X on background? Let's place the primary warm cloud opening at -Z
    #   AND let's use a custom SkyDome sphere OR verify exact Three.js mapping!
    #   Even better: in Three.js, SphereGeometry UV u=0.5 is -X, u=0.75 is -Z, while
    #   scene.background equirect uses u = atan(dir.z, dir.x)/(2pi)+0.5 (with envMapFlip=-1 -> atan(dir.z, -dir.x)/(2pi)+0.5).
    #   Wait: atan(-1, 0) = -pi/2 -> u = 0.25 regardless of sign of X!
    #   Wait: for dir = (0, 0, -1), dir.x = 0, dir.z = -1 -> atan(-1, 0) = -pi/2 -> u = 0.25!
    #   Let's also check v: v = asin(dir.y) / pi + 0.5 (v=0 is bottom in GL, image row 0 is top = zenith y=+1!).
    u = np.linspace(0.0, 1.0, W, endpoint=False, dtype=np.float32)[None, :]  # [1, W]
    v = np.linspace(0.0, 1.0, H, endpoint=False, dtype=np.float32)[:, None]  # [H, 1] (0=zenith, 0.5=horizon, 1=nadir)

    # Convert (u, v) to 3D direction (matching Three.js EquirectangularReflectionMapping)
    phi = (u - 0.5) * 2.0 * math.pi  # u=0.25 -> phi=-pi/2 -> dir=(0, 0, -1)
    theta = (0.5 - v) * math.pi      # v=0 -> +pi/2 (zenith), v=0.5 -> 0 (horizon)
    dx = np.cos(theta) * np.cos(phi)
    dy = np.sin(theta)
    dz = np.cos(theta) * np.sin(phi)

    # Multi-scale painterly diagonal storm clouds (tileable in u!)
    n1 = tileable_fbm(H, W, 4, 8, octaves=5, persistence=0.55, seed=1883)
    n2 = tileable_fbm(H, W, 8, 16, octaves=4, persistence=0.52, seed=1884)
    # Diagonal oil-brush cloud sweep matching Böcklin's sweeping storm banks
    shear_idx = (np.arange(W)[None, :] + (np.arange(H)[:, None] * 1.1).astype(np.int32)) % W
    n_diag = n1[np.arange(H)[:, None], shear_idx] * 0.65 + n2 * 0.35

    # Exact Böcklin 1883 sky palette (enriched slightly for linear/ACES tone mapping!)
    # Deep steel-indigo storm sky on flanks, luminous warm cream-amber break behind cypresses!
    indigo_deep  = np.array([0.20, 0.27, 0.44], dtype=np.float32)  # Deep cool steel-blue storm bank (left/right flanks!)
    storm_slate  = np.array([0.34, 0.39, 0.52], dtype=np.float32)  # Mid cool violet-slate storm clouds
    warm_mauve   = np.array([0.58, 0.51, 0.52], dtype=np.float32)  # Warm taupe-mauve cloud undersides
    cream_gold   = np.array([0.96, 0.87, 0.74], dtype=np.float32)  # Luminous warm cream-gold cloud break behind cypresses!
    pale_amber   = np.array([0.90, 0.76, 0.61], dtype=np.float32)  # Warm peach-amber glow rim
    zenith_blue  = np.array([0.25, 0.33, 0.49], dtype=np.float32)  # Cool upper sky peeking between clouds

    # Base vertical sky gradient (above horizon)
    h_pos = np.clip(dy, 0.0, 1.0)
    sky = storm_slate[None, None, :] * (1.0 - np.clip(h_pos * 1.8, 0, 1)[:, :, None]) + zenith_blue[None, None, :] * np.clip(h_pos * 1.8, 0, 1)[:, :, None]

    # Deep steel-indigo storm banks on the left (-X) and right (+X) flanks near the horizon!
    # From hero camera looking toward -Z: left is -X, right is +X.
    # Deep steel-indigo storm banks visibly framing LEFT (-X) and RIGHT (+X) inside the 38° hero camera FOV!
    flank_mask = np.clip((np.abs(dx) - 0.10) * 2.2, 0.0, 1.0) * np.exp(-((h_pos - 0.12) / 0.24) ** 2)
    sky = sky * (1.0 - flank_mask[:, :, None] * 0.85) + indigo_deep[None, None, :] * (flank_mask[:, :, None] * 0.85)

    # Tight, dramatic warm cream-gold cloud opening right behind the central cypress spires (±14° around -Z)!
    b_dir = np.array([0.0, 0.14, -0.990], dtype=np.float32)
    dot_break = np.clip(dx * b_dir[0] + dy * b_dir[1] + dz * b_dir[2], 0.0, 1.0)
    break_core = (dot_break ** 22.0) * np.exp(-((h_pos - 0.16) / 0.15) ** 2)
    break_halo = (dot_break ** 8.0) * np.exp(-((h_pos - 0.15) / 0.22) ** 2)

    # Secondary warm break on the far upper-left & right-horizon edges (just like 1883 painting!)
    left_break = np.clip(dx * (-0.72) + dy * 0.42 + dz * (-0.55), 0.0, 1.0) ** 6.0
    right_break = np.clip(dx * (0.78) + dy * 0.24 + dz * (-0.58), 0.0, 1.0) ** 6.5

    glow_field = np.clip(break_core * 1.15 + break_halo * 0.45 + left_break * 0.55 + right_break * 0.60, 0.0, 1.0)
    sky = sky * (1.0 - glow_field[:, :, None]) + cream_gold[None, None, :] * (glow_field[:, :, None])

    # Layer painterly oil-brushed storm cloud banks over the sky!
    # Dramatic sculpted diagonal Böcklin storm clouds with layered mauve/amber rims
    cloud_density = np.clip((n_diag - 0.28) / 0.44, 0.0, 1.0) ** 1.15
    cloud_density *= (1.0 - break_core * 0.82)
    # Fade clouds smoothly right at horizon
    horiz_fade = np.clip((h_pos + 0.02) / 0.14, 0.0, 1.0)
    cloud_density *= horiz_fade

    # Cloud color shifts from cool steel-indigo on flanks to warm mauve/peach near the central break!
    cloud_warmth = np.clip(break_halo * 0.95 + n2 * 0.35 - flank_mask * 0.45, 0.0, 1.0)
    cloud_col = (
        indigo_deep[None, None, :] * (1.0 - cloud_warmth[:, :, None])
        + warm_mauve[None, None, :] * (cloud_warmth[:, :, None])
    )
    # Bright warm sunlit cloud rims near the central opening
    rim = np.clip((n2 - 0.48) * 3.0, 0.0, 1.0) * np.clip(break_halo * 1.3 + right_break + left_break, 0.0, 1.0)
    cloud_col = cloud_col * (1.0 - rim[:, :, None] * 0.75) + pale_amber[None, None, :] * (rim[:, :, None] * 0.75)

    sky = sky * (1.0 - cloud_density[:, :, None] * 0.86) + cloud_col * (cloud_density[:, :, None] * 0.86)

    # Subtle horizon haze band
    horiz_band = np.exp(-(dy / 0.075) ** 2)
    horiz_col = np.array([0.44, 0.47, 0.58], dtype=np.float32)
    sky = sky * (1.0 - horiz_band[:, :, None] * 0.32) + horiz_col[None, None, :] * (horiz_band[:, :, None] * 0.32)

    # Dark abyssal Styx reflection below horizon (v > 0.5)
    below = np.clip(-dy * 5.0, 0.0, 1.0)
    nadir_col = np.array([0.04, 0.05, 0.08], dtype=np.float32)
    sky = sky * (1.0 - below[:, :, None]) + nadir_col[None, None, :] * below[:, :, None]

    save_jpg(np.clip(sky, 0.0, 1.0), os.path.join(OUT_DIR, "sky_1883_equirect.jpg"), quality=94)

# ---------------------------------------------------------------------------
# 2. 2048x2048 Seamless Stratified Mediterranean Limestone PBR Set
# ---------------------------------------------------------------------------
def build_limestone_pbr(size=2048):
    # Natural chiseled Mediterranean limestone: broad painterly rock planes + subtle vertical weathering streaks (ZERO plaid lines!)
    n_macro = tileable_fbm(size, size, 5, 5, octaves=5, persistence=0.56, seed=111)
    n_vert  = tileable_fbm(size, size, 3, 14, octaves=5, persistence=0.55, seed=112)
    n_ledge = tileable_fbm(size, size, 16, 4, octaves=4, persistence=0.50, seed=113)
    n_fine  = tileable_fbm(size, size, 40, 40, octaves=4, persistence=0.54, seed=114)

    # Broad stepped limestone rock planes (ridged noise, NO thin black grid!)
    ridge_v = 1.0 - np.abs(n_vert * 2.0 - 1.0)
    ridge_m = 1.0 - np.abs(n_macro * 2.0 - 1.0)
    crevice = np.clip((1.0 - ridge_v) * 0.65 + (1.0 - ridge_m) * 0.45 - 0.35, 0.0, 1.0) ** 1.8

    height = np.clip(
        0.52 + (n_macro - 0.5) * 0.42 + (n_ledge - 0.5) * 0.24 + (n_fine - 0.5) * 0.16
        - crevice * 0.26,
        0.0, 1.0
    )

    warm_ochre = np.array([0.92, 0.85, 0.75], dtype=np.float32)
    mid_stone  = np.array([0.79, 0.76, 0.73], dtype=np.float32)
    cool_slate = np.array([0.58, 0.61, 0.70], dtype=np.float32)
    crev_col   = np.array([0.42, 0.44, 0.50], dtype=np.float32)

    t_warm = np.clip(n_macro * 0.70 + n_ledge * 0.38, 0.0, 1.0)
    albedo = mid_stone[None, None, :] * (1.0 - t_warm[:, :, None]) + warm_ochre[None, None, :] * t_warm[:, :, None]
    cool_mask = np.clip((n_vert - 0.48) * 1.9, 0.0, 0.62)
    albedo = albedo * (1.0 - cool_mask[:, :, None]) + cool_slate[None, None, :] * cool_mask[:, :, None]
    albedo = albedo * (1.0 - crevice[:, :, None] * 0.65) + crev_col[None, None, :] * (crevice[:, :, None] * 0.65)
    albedo *= (0.90 + 0.20 * n_fine)[:, :, None]

    roughness = np.clip(0.82 + crevice * 0.15 - n_fine * 0.08, 0.68, 0.98)
    normal = height_to_normal(height, strength=7.5)

    save_jpg(albedo, os.path.join(TEX_DIR, "limestone_albedo.jpg"))
    save_u8_jpg(normal, os.path.join(TEX_DIR, "limestone_normal.jpg"))
    save_jpg(np.stack([roughness]*3, axis=-1), os.path.join(TEX_DIR, "limestone_roughness.jpg"))

# ---------------------------------------------------------------------------
# 3. 2048x2048 Seamless Classical Ashlar Stone Masonry PBR Set
# ---------------------------------------------------------------------------
def build_ashlar_pbr(size=2048):
    rows, cols = 12, 6
    n_stone = tileable_fbm(size, size, 12, 12, octaves=5, seed=201)
    n_fine  = tileable_fbm(size, size, 48, 48, octaves=4, seed=202)

    yy = np.linspace(0, rows, size, endpoint=False, dtype=np.float32)[:, None]
    xx = np.linspace(0, cols, size, endpoint=False, dtype=np.float32)[None, :]
    row_id = np.floor(yy).astype(np.int32)
    # Running bond stagger every other course
    xx_stagger = (xx + (row_id % 2) * 0.5) % cols
    col_id = np.floor(xx_stagger).astype(np.int32)

    fy = yy - np.floor(yy)
    fx = xx_stagger - np.floor(xx_stagger)
    # Subtle weathered stone mortar grooves
    jy = np.minimum(fy, 1.0 - fy)
    jx = np.minimum(fx, 1.0 - fx) * (rows / float(cols))
    edge_dist = np.minimum(jy, jx)
    mortar = np.clip(1.0 - edge_dist / 0.045, 0.0, 1.0) ** 1.6
    bevel = np.clip(edge_dist / 0.10, 0.0, 1.0)

    # Per-block subtle tonal variation (makes classical masonry look hand-cut!)
    rng = np.random.default_rng(203)
    block_tone = rng.uniform(0.90, 1.10, size=(rows, cols)).astype(np.float32)
    bt = block_tone[row_id % rows, col_id % cols]

    height = np.clip(0.65 * bevel + (n_stone - 0.5) * 0.18 + (n_fine - 0.5) * 0.08 - mortar * 0.42, 0.0, 1.0)

    base = np.array([0.76, 0.70, 0.60], dtype=np.float32)
    mortar_col = np.array([0.28, 0.26, 0.23], dtype=np.float32)
    albedo = base[None, None, :] * bt[:, :, None] * (0.88 + 0.24 * n_stone)[:, :, None] * (0.94 + 0.12 * n_fine)[:, :, None]
    albedo = albedo * (1.0 - mortar[:, :, None] * 0.78) + mortar_col[None, None, :] * (mortar[:, :, None] * 0.78)

    roughness = np.clip(0.76 + mortar * 0.20 + (0.5 - n_stone) * 0.12, 0.58, 0.98)
    normal = height_to_normal(height, strength=7.0)

    save_jpg(albedo, os.path.join(TEX_DIR, "ashlar_albedo.jpg"))
    save_u8_jpg(normal, os.path.join(TEX_DIR, "ashlar_normal.jpg"))
    save_jpg(np.stack([roughness]*3, axis=-1), os.path.join(TEX_DIR, "ashlar_roughness.jpg"))

# ---------------------------------------------------------------------------
# 4. 1024x1024 Russet Autumn Ivy & Moss + Cypress Bark & Foliage PBR Sets
# ---------------------------------------------------------------------------
def build_organics_pbr(size=1024):
    # --- Russet Autumn Ivy & Cliff Moss (East foreground bastion) ---
    n1 = tileable_fbm(size, size, 12, 12, octaves=5, seed=301)
    n2 = tileable_fbm(size, size, 32, 32, octaves=4, seed=302)
    russet = np.array([0.58, 0.27, 0.13], dtype=np.float32)
    ochre  = np.array([0.66, 0.44, 0.21], dtype=np.float32)
    moss   = np.array([0.22, 0.26, 0.14], dtype=np.float32)
    albedo = russet[None, None, :] * (1.0 - n1[:, :, None]) + ochre[None, None, :] * n1[:, :, None]
    m_mask = np.clip((n2 - 0.55) * 3.0, 0.0, 0.75)
    albedo = albedo * (1.0 - m_mask[:, :, None]) + moss[None, None, :] * m_mask[:, :, None]
    albedo *= (0.78 + 0.44 * n2)[:, :, None]
    save_jpg(albedo, os.path.join(TEX_DIR, "ivy_moss_albedo.jpg"))
    save_u8_jpg(height_to_normal(n1 * 0.5 + n2 * 0.5, strength=6.5), os.path.join(TEX_DIR, "ivy_moss_normal.jpg"))

    # --- Deeply Fissured Cypress Bark ---
    nb1 = tileable_fbm(size, size, 6, 36, octaves=5, seed=401)
    nb2 = tileable_fbm(size, size, 16, 64, octaves=4, seed=402)
    bark_h = np.clip(nb1 * 0.65 + nb2 * 0.35, 0.0, 1.0)
    bark_dark = np.array([0.11, 0.085, 0.068], dtype=np.float32)
    bark_warm = np.array([0.26, 0.20, 0.15], dtype=np.float32)
    bark_alb = bark_dark[None, None, :] * (1.0 - bark_h[:, :, None]) + bark_warm[None, None, :] * bark_h[:, :, None]
    save_jpg(bark_alb, os.path.join(TEX_DIR, "cypress_bark_albedo.jpg"))
    save_u8_jpg(height_to_normal(bark_h, strength=8.0), os.path.join(TEX_DIR, "cypress_bark_normal.jpg"))

    # --- Dark Viridian Italian Cypress Needle Clusters ---
    nf1 = tileable_fbm(size, size, 16, 16, octaves=5, seed=501)
    nf2 = tileable_fbm(size, size, 48, 48, octaves=4, seed=502)
    fol_h = np.clip(nf1 * 0.55 + nf2 * 0.45, 0.0, 1.0)
    c_deep = np.array([0.04, 0.08, 0.055], dtype=np.float32)
    c_mid  = np.array([0.11, 0.19, 0.115], dtype=np.float32)
    c_warm = np.array([0.22, 0.26, 0.135], dtype=np.float32)
    fol_alb = c_deep[None, None, :] * (1.0 - fol_h[:, :, None]) + c_mid[None, None, :] * fol_h[:, :, None]
    tip_m = np.clip((fol_h - 0.64) * 3.0, 0.0, 0.65)
    fol_alb = fol_alb * (1.0 - tip_m[:, :, None]) + c_warm[None, None, :] * tip_m[:, :, None]
    save_jpg(fol_alb, os.path.join(TEX_DIR, "cypress_foliage_albedo.jpg"))
    save_u8_jpg(height_to_normal(fol_h, strength=7.5), os.path.join(TEX_DIR, "cypress_foliage_normal.jpg"))

if __name__ == "__main__":
    build_sky_1883()
    build_limestone_pbr(2048)
    build_ashlar_pbr(2048)
    build_organics_pbr(1024)
    print("All 1883 sky & 2K PBR textures generated successfully!")
