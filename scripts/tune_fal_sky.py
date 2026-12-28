
import os, numpy as np
from PIL import Image

ROOT = "/workspace/isle-of-the-dead-3d-world"
sky_img = Image.open(os.path.join(ROOT, "fal_assets/sky_raw.jpg")).convert("RGB")
sky_img = sky_img.resize((2048, 1024), Image.Resampling.LANCZOS)
arr = np.asarray(sky_img, dtype=np.float32) / 255.0

# Gently compress the central golden opening horizontally & cool the flanking storm clouds
# so inside a 38-deg hero FOV (±19 deg around center) BOTH deep steel-indigo storm banks
# AND the luminous warm cream-gold center break behind the cypresses are dramatically visible!
H, W, _ = arr.shape
u = np.linspace(0.0, 1.0, W, dtype=np.float32)
v = np.linspace(0.0, 1.0, H, dtype=np.float32)
# Center of sky_raw is at u = 0.50. Apply a smooth nonlinear warp pulling flanking clouds inward toward center:
du = u - 0.5
# Warp du slightly so features at ±0.22 move inward to ±0.11 (right inside hero FOV!)
du_src = np.sign(du) * (np.abs(du * 2.0) ** 0.70) * 0.5
u_src = np.clip((du_src + 0.5) * (W - 1), 0, W - 1)
x0 = np.floor(u_src).astype(np.int32)
x1 = np.minimum(x0 + 1, W - 1)
frac = (u_src - x0)[None, :, None]
warped = arr[:, x0, :] * (1.0 - frac) + arr[:, x1, :] * frac

# Enhance Böcklin 1883 twilight mood: cooler steel-indigo flanks, cleaner warm cream-gold core
uu, vv = np.meshgrid(u, v)
dist_c = np.sqrt(((uu - 0.5) / 0.105) ** 2 + ((vv - 0.37) / 0.18) ** 2)
core_mask = np.exp(-dist_c ** 2)
flank_mask = np.clip(1.0 - core_mask * 1.15, 0.0, 1.0)

# Shift flanks toward Böcklin's cool slate-indigo-violet (less muddy yellow-green)
cool_tint = np.array([0.82, 0.88, 1.16], dtype=np.float32)
warm_tint = np.array([1.14, 1.05, 0.90], dtype=np.float32)
out = warped * (flank_mask[:, :, None] * cool_tint + (1.0 - flank_mask[:, :, None]) * warm_tint)
# Lift luminous cream-gold glow slightly right behind the central cypress spires
out = out + core_mask[:, :, None] * np.array([0.14, 0.11, 0.05], dtype=np.float32)
out = np.clip(out, 0.0, 1.0)

# Seamless wrap feathering at u=0/1 seam
rolled_half = np.roll(out, W // 2, axis=1)
w_f = 96
s_l = rolled_half[:, W // 2 - w_f:W // 2, :].copy()
s_r = rolled_half[:, W // 2:W // 2 + w_f, :].copy()
alpha = np.linspace(0.0, 1.0, w_f, dtype=np.float32)[None, :, None]
diff = (s_r[:, 0:1, :] - s_l[:, -1:, :]) * 0.5
rolled_half[:, W // 2 - w_f:W // 2, :] += diff * (alpha ** 1.5)
rolled_half[:, W // 2:W // 2 + w_f, :] -= diff * ((1.0 - alpha) ** 1.5)
seamless = np.roll(rolled_half, -(W // 2), axis=1)

# Align center (u=0.50) to Three.js -Z azimuth (u=0.25)
aligned = np.roll(seamless, -512, axis=1)
sky_out = os.path.join(ROOT, "public/assets/sky_1883_equirect.jpg")
Image.fromarray((np.clip(aligned, 0, 1) * 255).astype(np.uint8)).save(sky_out, quality=94, optimize=True)
print("Saved tuned 1883 oil skybox:", sky_out)
