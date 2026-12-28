#!/usr/bin/env python3
"""
High-Detail Sculptural 3D GLB Builder (v3 — ~130k+ tris, 9 PBR material slots,
proper tiled UVs for 2K PBR textures, fluted Doric columns, carved sarcophagus
altar, root-flared gnarled cypress trunks & multi-tufted organic crowns).
"""

import json
import math
import os
import struct
import numpy as np

def _hash3(ix, iy, iz):
    n = (ix * 374761393 + iy * 668265263 + iz * 2147483647) & 0xFFFFFFFF
    n = (n ^ (n >> 13)) * 1274126177 & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFFFF) / float(0x1000000)

def noise3(x, y, z):
    ix = np.floor(x).astype(np.int64)
    iy = np.floor(y).astype(np.int64)
    iz = np.floor(z).astype(np.int64)
    fx, fy, fz = x - ix, y - iy, z - iz
    ux, uy, uz = fx*fx*(3.0-2.0*fx), fy*fy*(3.0-2.0*fy), fz*fz*(3.0-2.0*fz)
    c000 = _hash3(ix, iy, iz);       c100 = _hash3(ix+1, iy, iz)
    c010 = _hash3(ix, iy+1, iz);     c110 = _hash3(ix+1, iy+1, iz)
    c001 = _hash3(ix, iy, iz+1);     c101 = _hash3(ix+1, iy, iz+1)
    c011 = _hash3(ix, iy+1, iz+1);   c111 = _hash3(ix+1, iy+1, iz+1)
    x00 = c000 + (c100 - c000) * ux; x10 = c010 + (c110 - c010) * ux
    x01 = c001 + (c101 - c001) * ux; x11 = c011 + (c111 - c011) * ux
    y0 = x00 + (x10 - x00) * uy;     y1 = x01 + (x11 - x01) * uy
    return (y0 + (y1 - y0) * uz) * 2.0 - 1.0

def fbm3(x, y, z, octaves=4):
    val = np.zeros_like(x, dtype=np.float64)
    amp, freq = 0.5, 1.0
    for _ in range(octaves):
        val += amp * noise3(x * freq, y * freq, z * freq)
        freq *= 2.08; amp *= 0.5
    return val

def compute_vertex_normals(verts, tris):
    v0, v1, v2 = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    nrm = np.zeros_like(verts, dtype=np.float64)
    np.add.at(nrm, tris[:, 0], fn)
    np.add.at(nrm, tris[:, 1], fn)
    np.add.at(nrm, tris[:, 2], fn)
    return np.divide(nrm, np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-8)).astype(np.float32)

class MeshBuilder:
    def __init__(self, name, material_idx=0):
        self.name = name
        self.material_idx = material_idx
        self.verts, self.normals, self.uvs, self.colors, self.indices = [], [], [], [], []
        self._vcount = 0

    def add_raw(self, verts, tris, colors=None, uvs=None, normals=None):
        v = np.asarray(verts, dtype=np.float32)
        t = np.asarray(tris, dtype=np.uint32)
        n_v = len(v)
        if n_v == 0 or len(t) == 0: return
        nrm = compute_vertex_normals(v, t) if normals is None else np.asarray(normals, dtype=np.float32)
        if uvs is None:
            uv = np.stack([(v[:, 0] + v[:, 2]) * 0.14, v[:, 1] * 0.14], axis=1).astype(np.float32)
        else:
            uv = np.asarray(uvs, dtype=np.float32)
        if colors is None:
            col = np.ones((n_v, 3), dtype=np.float32)
        else:
            col = np.asarray(colors, dtype=np.float32)
            if col.ndim == 1: col = np.tile(col.reshape(1, 3), (n_v, 1))
        col = np.clip(col, 0.0, 1.0)
        self.verts.append(v); self.normals.append(nrm); self.uvs.append(uv); self.colors.append(col)
        self.indices.append(t + self._vcount)
        self._vcount += n_v

    def add_box(self, center, size, color=(1.0, 1.0, 1.0), rot_y=0.0, noise_amp=0.0, subdiv=(2, 2, 2), uv_scale=0.18):
        cx, cy, cz = center
        sx, sy, sz = size
        nx, ny, nz = subdiv
        faces = [
            ((1, 0, 0), (0, 1, 0), (0, 0, 1), sx/2, sy, sz, ny, nz),
            ((-1, 0, 0), (0, 1, 0), (0, 0, -1), sx/2, sy, sz, ny, nz),
            ((0, 1, 0), (1, 0, 0), (0, 0, -1), sy/2, sx, sz, nx, nz),
            ((0, -1, 0), (1, 0, 0), (0, 0, 1), sy/2, sx, sz, nx, nz),
            ((0, 0, 1), (1, 0, 0), (0, 1, 0), sz/2, sx, sy, nx, ny),
            ((0, 0, -1), (-1, 0, 0), (0, 1, 0), sz/2, sx, sy, nx, ny),
        ]
        all_v, all_t, all_n, all_uv = [], [], [], []
        voff = 0
        c_rot, s_rot = math.cos(rot_y), math.sin(rot_y)
        for nvec, uvec, vvec, dist, su, sv, nu, nv in faces:
            u = np.linspace(-0.5, 0.5, nu + 1)
            vv = np.linspace(-0.5, 0.5, nv + 1)
            uu, vvv = np.meshgrid(u, vv, indexing='ij')
            uu, vvv = uu.ravel(), vvv.ravel()
            pts = np.outer(np.ones_like(uu) * dist, nvec) + np.outer(uu * su, uvec) + np.outer(vvv * sv, vvec)
            rx = pts[:, 0] * c_rot + pts[:, 2] * s_rot + cx
            ry = pts[:, 1] + cy
            rz = -pts[:, 0] * s_rot + pts[:, 2] * c_rot + cz
            pts = np.stack([rx, ry, rz], axis=1)
            rnx = nvec[0] * c_rot + nvec[2] * s_rot; rny = nvec[1]; rnz = -nvec[0] * s_rot + nvec[2] * c_rot
            if noise_amp > 0.0:
                d = fbm3(pts[:, 0] * 0.7, pts[:, 1] * 0.7, pts[:, 2] * 0.7, 3) * noise_amp
                pts[:, 0] += d * rnx; pts[:, 1] += d * rny; pts[:, 2] += d * rnz
            tris = []
            for i in range(nu):
                for j in range(nv):
                    a, b = voff + i*(nv+1) + j, voff + (i+1)*(nv+1) + j
                    c, d_i = voff + (i+1)*(nv+1) + (j+1), voff + i*(nv+1) + (j+1)
                    tris.append([a, b, c]); tris.append([a, c, d_i])
            nrms = np.tile(np.array([rnx, rny, rnz], dtype=np.float32), (len(pts), 1))
            f_uv = np.stack([(uu + 0.5) * su * uv_scale, (vvv + 0.5) * sv * uv_scale], axis=1).astype(np.float32)
            all_v.append(pts); all_t.append(np.array(tris, dtype=np.uint32)); all_n.append(nrms); all_uv.append(f_uv)
            voff += len(pts)

        verts = np.vstack(all_v).astype(np.float32)
        tris = np.vstack(all_t).astype(np.uint32)
        normals = compute_vertex_normals(verts, tris) if noise_amp > 0.0 else np.vstack(all_n).astype(np.float32)
        uvs = np.vstack(all_uv).astype(np.float32)

        # Vertex color carries subtle architectural AO & waterline damp tint (multiplied with 2K PBR albedo!)
        base = np.array(color, dtype=np.float32)
        height_ao = np.clip(0.80 + 0.20 * np.clip((verts[:, 1] - (cy - sy*0.5)) / max(sy, 0.4), 0.0, 1.0), 0.74, 1.02)
        water_moss = np.clip(1.0 - np.maximum(0.0, verts[:, 1] - 0.1) / 1.4, 0.0, 1.0)
        cols = base[None, :] * height_ao[:, None]
        moss_col = np.array([0.30, 0.36, 0.24], dtype=np.float32)
        cols = cols * (1.0 - water_moss[:, None] * 0.58) + moss_col[None, :] * (water_moss[:, None] * 0.58)
        self.add_raw(verts, tris, colors=cols, uvs=uvs, normals=normals)

    def add_cylinder(self, p0, p1, r0, r1, segs=16, rings=6, color=(1.0, 1.0, 1.0), noise_amp=0.0, flutes=0, flute_depth=0.0, root_flare=0.0):
        p0, p1 = np.array(p0, dtype=np.float64), np.array(p1, dtype=np.float64)
        axis = p1 - p0
        length = np.linalg.norm(axis)
        if length < 1e-5: return
        u = axis / length
        ref = np.array([0.0, 0.0, 1.0]) if abs(u[1]) > 0.9 else np.array([0.0, 1.0, 0.0])
        e1 = np.cross(u, ref); e1 /= np.linalg.norm(e1)
        e2 = np.cross(u, e1)
        angles = np.linspace(0, 2 * math.pi, segs, endpoint=False)
        verts, uvs = [], []
        for ri in range(rings + 1):
            t = ri / float(rings)
            r_base = r0 + (r1 - r0) * t
            # Optional organic root flare at tree base
            if root_flare > 0.0 and t < 0.35:
                flare_t = (1.0 - t / 0.35) ** 2
                r_base *= (1.0 + root_flare * flare_t)
            c = p0 + axis * t
            for si, a in enumerate(angles):
                r = r_base
                if flutes > 0:
                    r -= flute_depth * (0.5 + 0.5 * math.cos(a * flutes)) * math.sin(min(1.0, t * 5.0) * math.pi * 0.5)
                if root_flare > 0.0 and t < 0.45:
                    r *= (1.0 + 0.22 * ((1.0 - t/0.45)**1.6) * math.sin(a * 5.0 + 0.7))
                pt = c + (math.cos(a) * e1 + math.sin(a) * e2) * r
                verts.append(pt)
                uvs.append([si / float(segs) * 2.0, t * length * 0.35])
        verts = np.array(verts, dtype=np.float32)
        uvs = np.array(uvs, dtype=np.float32)
        if noise_amp > 0:
            d = fbm3(verts[:, 0] * 1.4, verts[:, 1] * 1.4, verts[:, 2] * 1.4, 2) * noise_amp
            verts += d[:, None] * 0.5
        tris = []
        for ri in range(rings):
            for si in range(segs):
                sn = (si + 1) % segs
                a, b, c, d_i = ri*segs+si, ri*segs+sn, (ri+1)*segs+sn, (ri+1)*segs+si
                tris.append([a, b, c]); tris.append([a, c, d_i])
        b_idx, t_idx = len(verts), len(verts) + 1
        verts = np.vstack([verts, p0.astype(np.float32), p1.astype(np.float32)])
        uvs = np.vstack([uvs, [[0.5, 0.0], [0.5, 1.0]]]).astype(np.float32)
        for si in range(segs):
            sn = (si + 1) % segs
            tris.append([b_idx, sn, si]); tris.append([t_idx, rings*segs+si, rings*segs+sn])
        cols = np.tile(np.array(color, dtype=np.float32), (len(verts), 1))
        self.add_raw(verts, np.array(tris, dtype=np.uint32), colors=cols, uvs=uvs)

    def add_doric_column(self, x, y0, z, height, radius=0.42, color=(0.94, 0.90, 0.84)):
        # Square plinth + torus base + fluted Doric shaft + echinus + square abacus
        self.add_box((x, y0 + 0.14, z), (radius*2.6, 0.28, radius*2.6), color, uv_scale=0.35)
        self.add_cylinder((x, y0 + 0.28, z), (x, y0 + 0.44, z), radius*1.18, radius*1.04, segs=16, rings=2, color=color)
        self.add_cylinder((x, y0 + 0.44, z), (x, y0 + height - 0.42, z), radius, radius*0.86, segs=24, rings=8, color=color, flutes=12, flute_depth=radius*0.10)
        self.add_cylinder((x, y0 + height - 0.42, z), (x, y0 + height - 0.20, z), radius*0.86, radius*1.18, segs=16, rings=2, color=color)
        self.add_box((x, y0 + height - 0.10, z), (radius*2.5, 0.20, radius*2.5), color, uv_scale=0.35)

    def finalize(self):
        if not self.verts: return None
        return {
            "name": self.name, "material": self.material_idx,
            "positions": np.vstack(self.verts).astype(np.float32),
            "normals": np.vstack(self.normals).astype(np.float32),
            "uvs": np.vstack(self.uvs).astype(np.float32),
            "colors": np.vstack(self.colors).astype(np.float32),
            "indices": np.vstack(self.indices).astype(np.uint32).ravel(),
        }

# ---------------------------------------------------------------------------
# High-Res Chiseled Mediterranean Limestone Monolith Cliff (nu=60, nv=40)
# ---------------------------------------------------------------------------
def add_chiseled_cliff(
    mb: MeshBuilder, center, rx, rz, height, rot_y=0.0, slope_x=0.0, slope_z=0.0,
    peak_offset=(0.0, 0.0), boxiness=0.44, strata_amp=0.48, crag_amp=1.25,
    nu=58, nv=38, tint=(0.94, 0.90, 0.86), seed_offset=0.0,
    flatten_inner_dir=None, spire_mode=False, is_ivy_bastion=False,
):
    cx, cz = center
    c_rot, s_rot = math.cos(rot_y), math.sin(rot_y)
    thetas = np.linspace(0, 2 * math.pi, nu, endpoint=False)
    vs = np.linspace(0.0, 1.0, nv)

    verts, uvs = [], []
    perim_est = 2.0 * math.pi * math.sqrt(0.5 * (rx*rx + rz*rz))

    for vi, v in enumerate(vs):
        if spire_mode:
            rad_scale = 1.06 - 0.88 * (v ** 1.32)
        elif v < 0.88:
            rad_scale = 1.06 - 0.12 * v
        else:
            rad_scale = 0.94 * (1.0 - 0.65 * ((v - 0.88) / 0.12))

        for ti, th in enumerate(thetas):
            ct, st = math.cos(th), math.sin(th)
            ang_c = (1.0 if ct >= 0 else -1.0) * (abs(ct) ** (1.0 - boxiness))
            ang_s = (1.0 if st >= 0 else -1.0) * (abs(st) ** (1.0 - boxiness))
            facet = 1.0 + 0.09 * math.cos(th * 5.0 + seed_offset) + 0.06 * math.sin(th * 9.0 - seed_offset * 1.3)

            lx = ang_c * rx * rad_scale * facet + peak_offset[0] * (v ** 1.3)
            lz = ang_s * rz * rad_scale * facet + peak_offset[1] * (v ** 1.3)

            if flatten_inner_dir is not None:
                fx, fz, f_lim = flatten_inner_dir
                proj = lx * fx + lz * fz
                if proj > f_lim:
                    lx -= (proj - f_lim) * fx * 0.86
                    lz -= (proj - f_lim) * fz * 0.86

            wx = cx + lx * c_rot + lz * s_rot
            wz = cz - lx * s_rot + lz * c_rot

            local_h = max(4.0, height + slope_x * (lx / max(rx, 1.0)) + slope_z * (lz / max(rz, 1.0)))
            y = -2.5 + (local_h + 2.5) * v

            # High-detail multi-octave chiseled limestone strata + vertical fissures
            fissure = fbm3(wx * 0.21 + seed_offset, y * 0.045, wz * 0.21 - seed_offset, 4)
            s_raw = math.sin(y * 1.15 + fissure * 2.1)
            strata = math.copysign(abs(s_raw) ** 0.62, s_raw) * 0.65
            crag = fbm3(wx * 0.11 + 9.2, y * 0.10 + 3.1, wz * 0.11 - 5.4, 3)

            disp = (fissure * crag_amp + strata * strata_amp + crag * crag_amp * 0.65) * (0.25 + 0.75 * min(1.0, v * 2.0))
            out_x = ct * c_rot + st * s_rot
            out_z = -ct * s_rot + st * c_rot
            wx += out_x * disp
            wz += out_z * disp
            wy = y + (crag * 1.4 + fissure * 0.65) * (v ** 1.2)
            verts.append([wx, wy, wz])
            uvs.append([(ti / float(nu)) * (perim_est / 11.0), (wy + 2.5) / 11.0])

    apex_x = cx + peak_offset[0] * c_rot + peak_offset[1] * s_rot
    apex_z = cz - peak_offset[0] * s_rot + peak_offset[1] * c_rot
    apex_idx = len(verts)
    verts.append([apex_x, height + 0.8, apex_z])
    uvs.append([0.5, (height + 3.3) / 11.0])

    verts = np.array(verts, dtype=np.float32)
    uvs = np.array(uvs, dtype=np.float32)
    tris = []
    for vi in range(nv - 1):
        for ti in range(nu):
            tn = (ti + 1) % nu
            a, b, c, d_i = vi*nu+ti, vi*nu+tn, (vi+1)*nu+tn, (vi+1)*nu+ti
            tris.append([a, b, c]); tris.append([a, c, d_i])
    top_ring = (nv - 1) * nu
    for ti in range(nu):
        tris.append([top_ring + ti, top_ring + (ti + 1) % nu, apex_idx])

    tris = np.array(tris, dtype=np.uint32)
    nrms = compute_vertex_normals(verts, tris)

    # Vertex color acts as painterly macro tint + baked AO (multiplied with 2K PBR limestone/ivy albedo!)
    n_macro = fbm3(verts[:, 0] * 0.14 + seed_offset, verts[:, 1] * 0.16, verts[:, 2] * 0.14, 3)
    base = np.array(tint, dtype=np.float32)
    ao = np.clip(0.84 + 0.20 * n_macro, 0.56, 1.10)
    cols = base[None, :] * ao[:, None]

    # Subtle cool indigo-slate tint on deep shadow-facing planes
    sun_dir = np.array([-0.55, 0.36, 0.75], dtype=np.float32); sun_dir /= np.linalg.norm(sun_dir)
    sun_f = np.clip(np.dot(nrms, sun_dir) * 0.5 + 0.5, 0.0, 1.0)
    cool_tint = np.array([0.62, 0.66, 0.80], dtype=np.float32)
    warm_tint = np.array([1.08, 0.99, 0.88], dtype=np.float32)
    cols *= (cool_tint[None, :] * (1.0 - sun_f[:, None]) + warm_tint[None, :] * sun_f[:, None])

    # Top mossy scrub tint on upward summit ledges
    if not is_ivy_bastion:
        up_m = np.clip((nrms[:, 1] - 0.58) * 2.4, 0.0, 1.0) * np.clip((verts[:, 1] - 6.0) / 8.0, 0.0, 1.0)
        cols = cols * (1.0 - up_m[:, None] * 0.52) + np.array([0.46, 0.50, 0.30], dtype=np.float32)[None, :] * (up_m[:, None] * 0.52)

    # Dark wet algae waterline band
    wet_m = np.clip(1.0 - np.maximum(0.0, verts[:, 1] + 0.2) / 1.65, 0.0, 1.0)
    cols = cols * (1.0 - wet_m[:, None] * 0.68) + np.array([0.22, 0.26, 0.18], dtype=np.float32)[None, :] * (wet_m[:, None] * 0.68)

    mb.add_raw(verts, tris, colors=cols, uvs=uvs, normals=nrms)

# ---------------------------------------------------------------------------
# Sculpted Organic Multi-Tuft Italian Cypress (Gnarled Trunk + Layered Crown)
# ---------------------------------------------------------------------------
def add_italian_cypress(mb_trunk: MeshBuilder, mb_foliage: MeshBuilder, x, y_base, z, height, base_radius, lean_x=0.0, lean_z=0.0, seed=1.0):
    trunk_h = min(4.2, height * 0.21)
    # Fluted, root-flared gnarled cedar/cypress trunk!
    mb_trunk.add_cylinder(
        (x, y_base - 0.4, z),
        (x + lean_x * 0.22, y_base + trunk_h + 1.5, z + lean_z * 0.22),
        base_radius * 0.22, base_radius * 0.11,
        segs=14, rings=8, color=(0.88, 0.84, 0.78), noise_amp=0.045, root_flare=0.45,
    )

    foliage_y0 = y_base + trunk_h * 0.58
    foliage_h = height - trunk_h * 0.58
    nu, nv = 26, 34
    thetas = np.linspace(0, 2 * math.pi, nu, endpoint=False)
    vs = np.linspace(0.0, 1.0, nv)

    verts, uvs = [], []
    for vi, v in enumerate(vs):
        wy = foliage_y0 + foliage_h * v
        if v < 0.13:
            prof = math.sin((v / 0.13) * math.pi * 0.5)
        else:
            t = (v - 0.13) / 0.87
            prof = (1.0 - t ** 1.46) ** 0.70
        if vi == 0 or vi == nv - 1: prof = 0.025
        # Subtle windswept graceful tip curve like Böcklin's 1883 cypresses!
        cx = x + lean_x * (v ** 1.45) + math.sin(v * 3.1 + seed) * 0.18 * (v ** 1.8)
        cz = z + lean_z * (v ** 1.45)
        for ti, th in enumerate(thetas):
            lobe = (
                1.0
                + 0.24 * math.sin(th * 5.0 + v * 11.0 + seed * 3.1)
                + 0.18 * math.cos(th * 3.0 - v * 16.0 + seed * 7.3)
                + 0.13 * math.sin(v * 30.0 + th * 4.0 + seed * 1.7)
            )
            r = base_radius * prof * lobe
            wx = cx + math.cos(th) * r
            wz = cz + math.sin(th) * r
            tuft = fbm3(wx * 0.75 + seed, wy * 0.55, wz * 0.75 - seed, 3) * (0.30 * base_radius * (0.3 + 0.7 * prof))
            wx += math.cos(th) * tuft; wz += math.sin(th) * tuft
            verts.append([wx, wy + tuft * 0.35, wz])
            uvs.append([(ti / float(nu)) * 3.0, v * (foliage_h / 4.5)])

    verts = np.array(verts, dtype=np.float32)
    uvs = np.array(uvs, dtype=np.float32)
    tris = []
    for vi in range(nv - 1):
        for ti in range(nu):
            tn = (ti + 1) % nu
            a, b, c, d_i = vi*nu+ti, vi*nu+tn, (vi+1)*nu+tn, (vi+1)*nu+ti
            tris.append([a, b, c]); tris.append([a, c, d_i])
    tris = np.array(tris, dtype=np.uint32)
    nrms = compute_vertex_normals(verts, tris)

    h_frac = np.clip((verts[:, 1] - foliage_y0) / max(foliage_h, 1.0), 0.0, 1.0)
    nf = fbm3(verts[:, 0] * 0.9 + seed, verts[:, 1] * 0.7, verts[:, 2] * 0.9, 3)
    ao = np.clip(0.55 + 0.52 * h_frac + 0.16 * nf, 0.38, 1.12)
    cols = np.stack([ao * 0.92, ao * 1.00, ao * 0.90], axis=1).astype(np.float32)
    mb_foliage.add_raw(verts, tris, colors=cols, uvs=uvs, normals=nrms)

    # Add 6 asymmetric protruding cypress bough tufts along the mid-crown so silhouette breaks organically!
    for k in range(6):
        tk = 0.18 + (k / 6.0) * 0.62
        ang = seed * 2.3 + k * 2.15
        rad_k = base_radius * (1.0 - tk * 0.62) * 0.68
        tx = x + lean_x * (tk ** 1.4) + math.cos(ang) * rad_k
        tz = z + lean_z * (tk ** 1.4) + math.sin(ang) * rad_k
        ty0 = foliage_y0 + foliage_h * tk
        th_k = foliage_h * 0.20
        mb_foliage.add_cylinder(
            (tx, ty0, tz), (tx + math.cos(ang)*0.35, ty0 + th_k, tz + math.sin(ang)*0.35),
            base_radius * 0.44 * (1.0 - tk*0.4), base_radius * 0.08,
            segs=10, rings=5, color=(0.82, 0.92, 0.80), noise_amp=0.18,
        )

def add_classical_urn(mb: MeshBuilder, x, y, z, scale=1.0, color=(0.94, 0.90, 0.84)):
    profile = [
        (0.0, 0.0), (0.38, 0.0), (0.38, 0.12), (0.28, 0.18),
        (0.16, 0.26), (0.14, 0.38), (0.34, 0.56), (0.44, 0.78),
        (0.39, 0.98), (0.24, 1.10), (0.31, 1.18), (0.35, 1.24),
        (0.26, 1.26), (0.20, 1.16), (0.0, 1.12),
    ]
    segs = 18
    angles = np.linspace(0, 2 * math.pi, segs, endpoint=False)
    verts = [[x + math.cos(a)*r*scale, y + py*scale, z + math.sin(a)*r*scale] for r, py in profile for a in angles]
    uvs = [[si/float(segs), ri/float(len(profile))] for ri in range(len(profile)) for si in range(segs)]
    verts = np.array(verts, dtype=np.float32); uvs = np.array(uvs, dtype=np.float32)
    tris = []
    for ri in range(len(profile) - 1):
        for si in range(segs):
            sn = (si + 1) % segs
            a, b, c, d_i = ri*segs+si, ri*segs+sn, (ri+1)*segs+sn, (ri+1)*segs+si
            tris.append([a, b, c]); tris.append([a, c, d_i])
    mb.add_raw(verts, np.array(tris, dtype=np.uint32), colors=np.tile(np.array(color, dtype=np.float32), (len(verts), 1)), uvs=uvs)

def build_scene():
    # 9 Distinct Named PBR Material Slots (bound to 2K PBR textures in Three.js!)
    materials = [
        {"name": "Limestone_Cliff",     "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.0, "roughnessFactor": 0.90}},
        {"name": "Classical_Ashlar",    "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.0, "roughnessFactor": 0.84}},
        {"name": "Cypress_Foliage",     "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.0, "roughnessFactor": 0.94}},
        {"name": "Cypress_Bark",        "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.0, "roughnessFactor": 0.92}},
        {"name": "Russet_Ivy_Bastion",  "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.0, "roughnessFactor": 0.90}},
        {"name": "Weathered_Wood",      "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.02, "roughnessFactor": 0.82}},
        {"name": "Ivory_Shroud",        "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.0, "roughnessFactor": 0.74}},
        {"name": "Aged_Bronze",         "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.78, "roughnessFactor": 0.38}},
        {"name": "Brazier_Embers",      "pbrMetallicRoughness": {"baseColorFactor": [1, 0.76, 0.38, 1], "metallicFactor": 0.0, "roughnessFactor": 0.35}, "emissiveFactor": [1.0, 0.54, 0.16]},
    ]

    nodes = {}
    def get_mb(name, mat=0):
        if name not in nodes: nodes[name] = MeshBuilder(name, mat)
        return nodes[name]

    # 1. WEST CLIFF MASSIF (Material 0: Limestone_Cliff)
    cw = get_mb("Cliffs_West", 0)
    add_chiseled_cliff(cw, (-18.5, 1.5), 7.4, 11.5, 23.6, rot_y=0.10, slope_x=3.2, slope_z=-1.5, peak_offset=(2.0, -1.0), boxiness=0.44, nu=60, nv=40, tint=(0.94, 0.91, 0.88), seed_offset=1.3, flatten_inner_dir=(1.0, 0.0, 4.6))
    add_chiseled_cliff(cw, (-22.4, 6.0), 4.2, 7.8, 19.8, rot_y=-0.06, slope_x=2.4, slope_z=-1.0, peak_offset=(0.8, -0.5), boxiness=0.48, nu=44, nv=32, tint=(0.98, 0.94, 0.89), seed_offset=5.7)
    add_chiseled_cliff(cw, (-16.5, 13.8), 4.0, 4.5, 10.8, rot_y=0.22, slope_x=-0.8, slope_z=-1.4, peak_offset=(-0.2, -0.4), boxiness=0.44, nu=40, nv=26, tint=(0.95, 0.90, 0.85), seed_offset=9.2)
    add_chiseled_cliff(cw, (-15.8, -11.0), 6.6, 6.8, 18.8, rot_y=-0.35, slope_x=1.5, slope_z=1.5, peak_offset=(0.4, 0.4), boxiness=0.42, nu=44, nv=30, tint=(0.88, 0.87, 0.88), seed_offset=14.1)

    # 2. EAST CLIFF MASSIF (Material 0: Limestone_Cliff + Material 4: Russet_Ivy_Bastion!)
    ce = get_mb("Cliffs_East", 0)
    add_chiseled_cliff(ce, (18.2, 2.0), 6.4, 10.0, 22.5, rot_y=-0.08, slope_x=2.6, slope_z=1.2, peak_offset=(1.4, 1.0), boxiness=0.48, nu=58, nv=40, tint=(0.98, 0.93, 0.87), seed_offset=21.4, flatten_inner_dir=(-1.0, 0.0, 4.3))
    add_chiseled_cliff(ce, (26.2, 4.5), 3.6, 4.4, 17.5, rot_y=0.14, slope_x=-1.2, slope_z=0.5, peak_offset=(-0.4, 0.0), boxiness=0.36, nu=40, nv=32, tint=(0.88, 0.86, 0.85), seed_offset=33.5, spire_mode=True)
    add_chiseled_cliff(ce, (15.0, -10.6), 6.4, 6.6, 17.8, rot_y=0.38, slope_x=-1.2, slope_z=1.2, peak_offset=(-0.5, 0.4), boxiness=0.42, nu=44, nv=30, tint=(0.90, 0.88, 0.87), seed_offset=39.2)

    # Iconic East Foreground Bastion draped with warm russet autumn ivy & cliff moss!
    ivy_b = get_mb("East_Ivy_Bastion", 4)
    add_chiseled_cliff(ivy_b, (13.0, 12.8), 4.8, 4.5, 8.2, rot_y=-0.20, slope_x=0.8, slope_z=-1.0, peak_offset=(0.2, -0.4), boxiness=0.42, nu=44, nv=28, tint=(0.96, 0.90, 0.85), seed_offset=28.9, is_ivy_bastion=True)

    # 3. REAR 360° SEA-CLIFFS (Material 0: Limestone_Cliff)
    cb = get_mb("Cliffs_Back", 0)
    add_chiseled_cliff(cb, (0.0, -17.2), 13.5, 5.8, 15.8, rot_y=0.0, slope_x=0.6, slope_z=1.8, peak_offset=(0.0, -0.5), boxiness=0.44, nu=58, nv=34, tint=(0.88, 0.86, 0.87), seed_offset=45.6)
    add_chiseled_cliff(cb, (-9.6, -15.8), 6.8, 5.6, 17.4, rot_y=0.28, slope_x=-1.0, slope_z=1.4, peak_offset=(-0.5, -0.5), boxiness=0.42, nu=44, nv=30, tint=(0.86, 0.85, 0.87), seed_offset=51.1)
    add_chiseled_cliff(cb, (9.6, -15.6), 6.8, 5.6, 16.8, rot_y=-0.26, slope_x=1.0, slope_z=1.4, peak_offset=(0.4, -0.5), boxiness=0.42, nu=44, nv=30, tint=(0.88, 0.87, 0.87), seed_offset=56.4)
    for rx_p, rz_p, rr, rh, sd in [(-13.8, -22.0, 3.2, 6.2, 61.0), (-3.0, -23.6, 2.8, 4.8, 63.0), (7.2, -23.0, 3.5, 6.8, 65.0), (16.5, -18.8, 3.0, 5.6, 67.0), (-25.2, -4.5, 2.8, 6.0, 69.0)]:
        add_chiseled_cliff(cb, (rx_p, rz_p), rr, rr*0.85, rh, boxiness=0.36, strata_amp=0.25, crag_amp=0.60, nu=26, nv=20, tint=(0.76, 0.75, 0.78), seed_offset=sd, spire_mode=True)
    for i in range(-3, 4):
        cb.add_box((i * 2.8, 15.8, -14.8 + abs(i) * 0.25), (2.4, 1.1, 0.7), (0.86, 0.84, 0.80), noise_amp=0.04)

    # 4. LANDING DOCK & CLASSICAL GATE PIERS (Material 1: Classical_Ashlar)
    ld = get_mb("Landing_Dock", 1)
    ash = (0.94, 0.90, 0.84); ash_cap = (1.0, 0.96, 0.90)
    ld.add_box((-8.2, 0.9, 10.6), (9.8, 2.8, 2.4), ash, noise_amp=0.025, subdiv=(6, 3, 2))
    ld.add_box((-8.2, 2.38, 10.6), (10.1, 0.26, 2.68), ash_cap, noise_amp=0.012, subdiv=(6, 1, 2))
    ld.add_box((7.8, 0.9, 10.6), (9.0, 2.8, 2.4), ash, noise_amp=0.025, subdiv=(6, 3, 2))
    ld.add_box((7.8, 2.38, 10.6), (9.3, 0.26, 2.68), ash_cap, noise_amp=0.012, subdiv=(6, 1, 2))
    ld.add_box((-5.2, 0.05, 12.1), (4.2, 0.9, 1.4), (0.78, 0.76, 0.70), noise_amp=0.02)
    ld.add_box((5.2, 0.05, 12.1), (4.2, 0.9, 1.4), (0.78, 0.76, 0.70), noise_amp=0.02)
    for sx in (-3.05, 3.05):
        ld.add_box((sx, 1.65, 10.55), (1.38, 3.6, 1.55), ash, noise_amp=0.02, subdiv=(2, 4, 2))
        ld.add_box((sx, 3.55, 10.55), (1.64, 0.28, 1.80), ash_cap, noise_amp=0.01)
        ld.add_box((sx, 3.78, 10.55), (1.32, 0.20, 1.46), ash_cap, noise_amp=0.008)
    for bx in (-5.6, 5.6):
        ld.add_cylinder((bx, 0.45, 12.2), (bx, 1.05, 12.2), 0.22, 0.18, segs=12, rings=2, color=(0.76, 0.74, 0.70))

    # 5. WALKABLE ENTRANCE STAIRS & TERRACE STAIRS (Material 1: Classical_Ashlar)
    es = get_mb("Entrance_Stairs", 1)
    for i in range(9):
        t = i / 8.0
        es.add_box((0.0, 0.08 + t*1.57 - 0.18, 11.9 - t*3.6), (4.72, 0.36, 0.52), (0.94, 0.90, 0.84), noise_amp=0.01, subdiv=(4, 1, 1))
    for sx in (-2.48, 2.48):
        es.add_box((sx, 1.15, 10.0), (0.34, 2.1, 3.8), ash, noise_amp=0.015)
    for i in range(16):
        t = i / 15.0
        es.add_box((-10.5, 1.68 + t*3.72 - 0.16, 4.6 - t*7.2), (2.2, 0.34, 0.54), ash, noise_amp=0.012, subdiv=(2, 1, 1))
    es.add_box((-9.35, 3.9, 1.0), (0.32, 3.8, 7.6), ash, noise_amp=0.015)
    for i in range(16):
        t = i / 15.0
        es.add_box((10.4, 1.68 + t*3.92 - 0.16, -1.2 + t*6.4), (2.2, 0.34, 0.52), ash, noise_amp=0.012, subdiv=(2, 1, 1))
    es.add_box((9.25, 3.95, 2.0), (0.32, 3.9, 6.8), ash, noise_amp=0.015)

    # 6. WEST ROCK-CUT TOMB COLONNADE (Material 1: Classical_Ashlar + Fluted Doric Columns!)
    tw = get_mb("Tomb_Colonnade_West", 1)
    tw.add_box((-12.6, 8.2, 6.8), (2.8, 2.6, 6.4), (1.0, 0.98, 0.94), noise_amp=0.02, subdiv=(3, 3, 4))
    tw.add_box((-12.5, 9.6, 6.8), (3.1, 0.28, 6.7), (1.0, 0.99, 0.96), noise_amp=0.01)
    tw.add_box((-11.8, 5.15, -4.6), (3.8, 0.55, 5.6), ash, noise_amp=0.015, subdiv=(3, 1, 4))
    tw.add_box((-9.95, 5.95, -4.6), (0.35, 1.15, 5.6), ash_cap, noise_amp=0.012)

    col_x = -12.8
    tw.add_box((col_x - 1.9, 11.8, 1.8), (0.8, 4.4, 13.8), (0.12, 0.12, 0.15))
    tw.add_box((col_x + 0.35, 14.15, 1.8), (2.3, 0.65, 14.2), (0.90, 0.87, 0.82), noise_amp=0.015, subdiv=(2, 1, 6))
    tw.add_box((col_x + 0.62, 14.62, 1.8), (2.7, 0.35, 14.6), (0.96, 0.92, 0.86), noise_amp=0.012, subdiv=(2, 1, 6))
    tw.add_box((col_x + 0.25, 9.65, 1.8), (2.2, 0.48, 14.0), (0.88, 0.85, 0.80), noise_amp=0.012)
    for pz in (-4.4, -1.3, 1.8, 4.9, 8.0):
        tw.add_doric_column(col_x + 0.25, 9.88, pz, 4.0, radius=0.44, color=(0.90, 0.87, 0.82))
    tw.add_box((-13.6, 4.6, 4.5), (1.8, 6.2, 9.2), (0.68, 0.67, 0.66), noise_amp=0.025, subdiv=(2, 4, 4))
    for lz in (2.2, 5.8):
        tw.add_box((-12.55, 3.8, lz), (0.7, 3.8, 1.85), (0.10, 0.10, 0.12))
        tw.add_doric_column(-12.25, 1.8, lz - 1.1, 3.9, radius=0.28, color=(0.88, 0.84, 0.78))
        tw.add_doric_column(-12.25, 1.8, lz + 1.1, 3.9, radius=0.28, color=(0.88, 0.84, 0.78))
        tw.add_box((-12.25, 5.95, lz), (0.95, 0.46, 2.85), (0.92, 0.88, 0.82), noise_amp=0.012)

    # 7. EAST CLASSICAL PORTICO & OVERLOOK TERRACE (Material 1: Classical_Ashlar)
    te = get_mb("Tomb_Colonnade_East", 1)
    te.add_box((12.4, 6.9, 6.8), (4.6, 2.8, 5.2), (1.0, 0.98, 0.92), noise_amp=0.02, subdiv=(3, 3, 3))
    te.add_box((12.4, 8.42, 6.8), (4.9, 0.28, 5.5), (1.0, 0.99, 0.95), noise_amp=0.01)
    te.add_box((11.4, 5.35, 6.5), (3.8, 0.5, 5.8), ash, noise_amp=0.015, subdiv=(3, 1, 4))
    te.add_box((9.55, 6.1, 6.5), (0.34, 1.1, 5.6), ash_cap, noise_amp=0.012)

    px, pz = 12.6, 5.2
    te.add_box((px + 1.2, 10.6, pz), (1.4, 4.1, 2.4), (0.09, 0.09, 0.11))
    te.add_doric_column(px, 8.56, pz - 1.15, 4.15, radius=0.36, color=(0.98, 0.94, 0.88))
    te.add_doric_column(px, 8.56, pz + 1.15, 4.15, radius=0.36, color=(0.98, 0.94, 0.88))
    te.add_box((px - 0.15, 12.92, pz), (1.35, 0.52, 3.25), (0.98, 0.94, 0.88), noise_amp=0.012)
    te.add_box((px - 0.25, 13.32, pz), (1.58, 0.28, 3.55), (1.0, 0.96, 0.90), noise_amp=0.01)

    # 8. CENTRAL SUNKEN SANCTUARY COURTYARD + CARVED STEPPED SARCOPHAGUS ALTAR (Material 1)
    sc = get_mb("Sanctuary_Courtyard", 1)
    r_rings, r_segs = 18, 44
    floor_v = [[0.0, 1.65, -0.5]]
    floor_uv = [[0.0, 0.0]]
    for ri in range(1, r_rings + 1):
        frac = ri / float(r_rings)
        for si in range(r_segs):
            a = (si / float(r_segs)) * 2 * math.pi
            wx, wz = math.cos(a) * 13.5 * frac, -0.8 + math.sin(a) * 12.2 * frac
            und = fbm3(wx * 0.35, 0.0, wz * 0.35, 2) * 0.04
            rim = max(0.0, frac - 0.82) * 1.4
            floor_v.append([wx, 1.65 + und + rim, wz])
            floor_uv.append([wx * 0.22, wz * 0.22])
    floor_v = np.array(floor_v, dtype=np.float32); floor_uv = np.array(floor_uv, dtype=np.float32)
    floor_t = []
    for si in range(r_segs): floor_t.append([0, 1 + (si + 1) % r_segs, 1 + si])
    for ri in range(1, r_rings):
        for si in range(r_segs):
            sn = (si + 1) % r_segs
            a, b, c, d_i = 1+(ri-1)*r_segs+si, 1+(ri-1)*r_segs+sn, 1+ri*r_segs+sn, 1+ri*r_segs+si
            floor_t.append([a, b, c]); floor_t.append([a, c, d_i])
    floor_t = np.array(floor_t, dtype=np.uint32)
    dist_c = np.sqrt(floor_v[:, 0]**2 + (floor_v[:, 2] + 0.8)**2)
    moss_r = np.clip((dist_c - 6.8) / 5.5, 0.0, 1.0)
    f_cols = np.array([0.84, 0.80, 0.74], dtype=np.float32)[None, :] * (1.0 - moss_r[:, None]*0.65) + np.array([0.34, 0.40, 0.26], dtype=np.float32)[None, :] * (moss_r[:, None]*0.65)
    sc.add_raw(floor_v, floor_t, colors=f_cols, uvs=floor_uv)

    # Carved Stepped Classical Sarcophagus Altar (moulded plinths + recessed panels + cornice lid + corner acroteria!)
    sc.add_cylinder((0.0, 1.60, -1.5), (0.0, 1.88, -1.5), 2.65, 2.55, segs=8, rings=1, color=(0.88, 0.84, 0.78))
    sc.add_cylinder((0.0, 1.88, -1.5), (0.0, 2.15, -1.5), 2.05, 1.95, segs=8, rings=1, color=(0.94, 0.90, 0.84))
    sc.add_box((0.0, 2.26, -1.5), (1.76, 0.22, 1.38), (0.95, 0.91, 0.85), uv_scale=0.35)
    sc.add_box((0.0, 2.76, -1.5), (1.46, 0.84, 1.12), (0.90, 0.86, 0.80), uv_scale=0.35)
    # Recessed decorative sarcophagus panels + 4 corner pilasters
    for cx_a in (-0.72, 0.72):
        for cz_a in (-2.04, -0.96):
            sc.add_box((cx_a, 2.76, cz_a), (0.22, 0.88, 0.22), (0.98, 0.94, 0.88), uv_scale=0.4)
    sc.add_box((0.0, 3.26, -1.5), (1.78, 0.20, 1.40), (0.98, 0.94, 0.88), uv_scale=0.35)
    sc.add_box((0.0, 3.44, -1.5), (1.42, 0.18, 1.06), (0.96, 0.92, 0.86), uv_scale=0.35)

    # 9. STONE ARCHES, FLUTED COLONNADE, URNS & ORNATE BRONZE TRIPOD BRAZIERS
    sa = get_mb("Stone_Arches", 1)
    for ax in (-5.2, 0.0, 5.2):
        sa.add_box((ax, 4.1, -11.4), (3.1, 5.0, 1.0), (0.10, 0.10, 0.12))
        sa.add_doric_column(ax - 1.75, 1.65, -10.55, 4.9, radius=0.38, color=(0.90, 0.86, 0.80))
        sa.add_doric_column(ax + 1.75, 1.65, -10.55, 4.9, radius=0.38, color=(0.90, 0.86, 0.80))
        sa.add_box((ax, 6.85, -10.6), (4.45, 0.72, 1.55), (0.92, 0.88, 0.82), noise_amp=0.015)
        sa.add_box((ax, 7.35, -10.55), (4.80, 0.34, 1.78), (0.96, 0.92, 0.86), noise_amp=0.012)

    for ux, uy, uz, usc in [(-3.05, 3.88, 10.55, 0.70), (3.05, 3.88, 10.55, 0.70), (-3.8, 1.65, 5.4, 0.88), (3.8, 1.65, 5.4, 0.88), (-4.0, 1.65, -6.2, 0.88), (4.0, 1.65, -6.2, 0.88)]:
        if uy < 2.0:
            sa.add_box((ux, uy + 0.52, uz), (0.96, 1.04, 0.96), (0.90, 0.86, 0.80), noise_amp=0.01)
            add_classical_urn(sa, ux, uy + 1.04, uz, scale=usc)
        else:
            add_classical_urn(sa, ux, uy, uz, scale=usc)

    for bx, bz, rot in [(-6.4, 1.2, math.pi/2), (6.4, 1.2, math.pi/2), (-5.4, 6.6, 0.25), (5.4, 6.6, -0.25)]:
        sa.add_box((bx, 2.15, bz), (2.3, 0.18, 0.68), ash_cap, rot_y=rot, noise_amp=0.008)
        sa.add_box((bx, 1.85, bz), (1.8, 0.48, 0.48), ash, rot_y=rot, noise_amp=0.01)

    # Ornate Bronze Tripod Braziers (3 legs + ring + fluted fire bowl + layered glowing ember core!)
    brz = get_mb("Brazier_Bronze", 7)
    emb = get_mb("Brazier_Embers", 8)
    for bx, by, bz in [(-2.6, 1.65, 7.2), (2.6, 1.65, 7.2), (-3.0, 1.65, -1.5), (3.0, 1.65, -1.5), (-10.8, 5.42, -3.5), (10.6, 5.60, 6.5)]:
        for leg in range(3):
            la = leg * (2.0 * math.pi / 3.0)
            brz.add_cylinder((bx + math.cos(la)*0.30, by, bz + math.sin(la)*0.30), (bx + math.cos(la)*0.16, by + 1.15, bz + math.sin(la)*0.16), 0.045, 0.035, segs=8, rings=3, color=(0.28, 0.24, 0.18))
        brz.add_cylinder((bx, by + 1.08, bz), (bx, by + 1.44, bz), 0.16, 0.44, segs=16, rings=3, color=(0.30, 0.26, 0.19))
        emb.add_cylinder((bx, by + 1.36, bz), (bx, by + 1.54, bz), 0.34, 0.16, segs=12, rings=2, color=(1.0, 0.68, 0.28))

    # 10. TOWERING 3D ITALIAN CYPRESS GROVE (Separate Bark Trunks [mat 3] + Multi-Tufted Crowns [mat 2])
    c_trunks = get_mb("Cypress_Trunks", 3)
    cg = get_mb("Cypress_Grove", 2)
    cypress_specs = [
        (3.8, -5.2, 26.8, 2.30, -0.38, 0.15, 1.1),
        (-4.2, -3.8, 25.0, 2.20, 0.28, 0.10, 2.2),
        (-7.6, 0.6, 22.4, 2.00, 0.30, -0.10, 3.3),
        (-8.6, 5.2, 19.6, 1.72, 0.22, 0.15, 4.4),
        (-6.6, -6.2, 23.2, 2.05, 0.18, -0.15, 5.5),
        (-9.6, -6.6, 20.4, 1.82, 0.35, 0.0, 6.6),
        (7.6, 0.8, 22.0, 1.92, -0.25, 0.12, 7.7),
        (8.4, 4.8, 18.8, 1.65, -0.30, -0.10, 8.8),
        (6.6, -6.0, 22.6, 2.00, -0.20, 0.18, 9.9),
        (9.2, -6.6, 19.8, 1.78, -0.28, -0.12, 10.1),
        (-1.4, -8.8, 23.4, 2.05, 0.10, -0.15, 11.2),
        (2.0, -9.2, 22.0, 1.90, -0.15, 0.08, 12.3),
        (-4.0, -9.4, 20.8, 1.85, 0.15, 0.12, 13.4),
        (4.8, -9.2, 20.4, 1.80, -0.18, -0.10, 14.5),
        (-7.2, -9.8, 18.5, 1.70, 0.20, 0.05, 15.6),
        (7.4, -9.6, 18.2, 1.68, -0.22, 0.08, 16.7),
        (-6.0, 4.8, 17.8, 1.50, 0.15, 0.10, 17.8),
        (6.0, 4.4, 18.4, 1.54, -0.18, 0.08, 18.9),
    ]
    for cx_p, cz_p, ch, cr, lx, lz, sd in cypress_specs:
        add_italian_cypress(c_trunks, cg, cx_p, 1.65, cz_p, ch, cr, lean_x=lx, lean_z=lz, seed=sd)

    # 11. CHARON'S BOAT, SHROUDED FIGURE, BOATMAN & COFFIN
    bx0, bz0, byaw = -5.6, 19.2, 0.34
    cb_cos, cb_sin = math.cos(byaw), math.sin(byaw)
    def boat_pt(lx, ly, lz):
        return (bx0 + lx * cb_cos + lz * cb_sin, ly, bz0 - lx * cb_sin + lz * cb_cos)

    boat = get_mb("Charon_Boat", 5)
    n_len, n_prof = 24, 14
    hull_verts = []
    for i in range(n_len):
        u = (i / float(n_len - 1)) * 2.0 - 1.0
        lx = u * 2.75; beam = 0.80 * (1.0 - (u**2)*0.88); sheer = 0.50 + 0.24*(u**2); keel_y = -0.12 + 0.16*(u**2)
        for j in range(n_prof):
            v = (j / float(n_prof - 1)) * 2.0 - 1.0
            hull_verts.append(boat_pt(lx, keel_y + (sheer - keel_y) * (abs(v) ** 1.65), v * beam))
    hull_verts = np.array(hull_verts, dtype=np.float32)
    hull_tris = []
    for i in range(n_len - 1):
        for j in range(n_prof - 1):
            a, b, c, d_i = i*n_prof+j, (i+1)*n_prof+j, (i+1)*n_prof+(j+1), i*n_prof+(j+1)
            hull_tris.extend([[a, c, b], [a, d_i, c], [a, b, c], [a, c, d_i]])
    hull_cols = np.tile(np.array([0.14, 0.12, 0.10], dtype=np.float32), (len(hull_verts), 1))
    hull_cols[hull_verts[:, 1] > 0.44] = np.array([0.26, 0.21, 0.17], dtype=np.float32)
    boat.add_raw(hull_verts, np.array(hull_tris, dtype=np.uint32), colors=hull_cols)
    for tx in (-1.35, 0.0, 1.25):
        boat.add_box(boat_pt(tx, 0.35, 0.0), (0.36, 0.07, 1.18), (0.22, 0.18, 0.14), rot_y=byaw)
    boat.add_cylinder(boat_pt(-1.1, 0.72, -0.35), boat_pt(-2.5, -0.08, -1.65), 0.035, 0.03, segs=8, rings=2, color=(0.32, 0.26, 0.20))
    boat.add_box(boat_pt(-2.65, -0.10, -1.78), (0.65, 0.04, 0.18), (0.36, 0.30, 0.22), rot_y=byaw + 0.7)

    sf = get_mb("Shrouded_Figure", 6)
    fx, fy0, fz = boat_pt(0.18, 0.34, 0.04)
    nu_f, nv_f = 32, 32
    f_verts = []
    for vi in range(nv_f):
        v = vi / float(nv_f - 1)
        y = fy0 + v * 2.08
        if v < 0.68: r = 0.36 - 0.10 * (v / 0.68)
        elif v < 0.80: r = 0.26 + 0.04 * math.sin(((v - 0.68)/0.12)*math.pi)
        elif v < 0.90: r = 0.26 - 0.11 * ((v - 0.80)/0.10)
        else: r = 0.15 * math.cos(((v - 0.90)/0.10)*math.pi*0.48)
        for ti in range(nu_f):
            th = (ti / float(nu_f)) * 2 * math.pi
            folds = 1.0 + (0.03*math.sin(th*5.0) if v > 0.82 else (0.12*math.sin(th*7.0 + v*1.8) + 0.07*math.cos(th*4.0 - v*2.5)))
            f_verts.append([fx + math.cos(th)*r*folds*0.92, y, fz + math.sin(th)*r*folds*1.08])
    f_verts = np.array(f_verts, dtype=np.float32)
    f_tris = [[vi*nu_f+ti, vi*nu_f+(ti+1)%nu_f, (vi+1)*nu_f+(ti+1)%nu_f] for vi in range(nv_f-1) for ti in range(nu_f)] +              [[vi*nu_f+ti, (vi+1)*nu_f+(ti+1)%nu_f, (vi+1)*nu_f+ti] for vi in range(nv_f-1) for ti in range(nu_f)]
    f_tris = np.array(f_tris, dtype=np.uint32)
    f_nrm = compute_vertex_normals(f_verts, f_tris)
    h_f = np.clip((f_verts[:, 1] - fy0) / 2.08, 0.0, 1.0)
    fold_shade = np.clip(0.88 + 0.12 * h_f + 0.05 * f_nrm[:, 2], 0.78, 1.0)
    sf.add_raw(f_verts, f_tris, colors=np.array([0.98, 0.96, 0.91], dtype=np.float32)[None, :] * fold_shade[:, None], normals=f_nrm)

    bm = get_mb("Boatman", 5)
    bm.add_cylinder(boat_pt(-1.35, 0.36, -0.05), boat_pt(-1.12, 1.28, -0.10), 0.32, 0.22, segs=12, rings=4, color=(0.15, 0.14, 0.15), noise_amp=0.03)
    bm.add_cylinder(boat_pt(-1.10, 1.26, -0.10), boat_pt(-1.05, 1.56, -0.10), 0.15, 0.11, segs=10, rings=2, color=(0.48, 0.18, 0.16))
    bm.add_cylinder(boat_pt(-1.15, 1.10, -0.18), boat_pt(-1.10, 0.74, -0.35), 0.09, 0.07, segs=8, rings=2, color=(0.18, 0.16, 0.16))

    cf = get_mb("Coffin", 6)
    cf.add_box(boat_pt(1.25, 0.64, 0.0), (1.38, 0.58, 0.76), (0.91, 0.88, 0.81), rot_y=byaw, noise_amp=0.015, subdiv=(3, 2, 2))
    cf.add_box(boat_pt(1.25, 0.54, 0.0), (1.44, 0.44, 0.84), (0.87, 0.84, 0.78), rot_y=byaw, noise_amp=0.02, subdiv=(3, 2, 2))
    for k in range(8):
        ang = (k / 8.0) * 2 * math.pi
        gp = boat_pt(1.25 + math.cos(ang)*0.28, 0.96, math.sin(ang)*0.22)
        cf.add_cylinder(gp, (gp[0], gp[1] + 0.09, gp[2]), 0.09, 0.06, segs=8, rings=1, color=(0.76, 0.36, 0.38) if k % 2 == 0 else (0.22, 0.35, 0.18))

    return [mb.finalize() for mb in nodes.values() if mb.finalize() is not None], materials

def export_glb(meshes, materials, out_path):
    bin_chunks, buffer_views, accessors, gltf_meshes, gltf_nodes = [], [], [], [], []
    byte_offset = 0
    def append_buffer(data_bytes, target=None):
        nonlocal byte_offset
        pad = (4 - (len(data_bytes) % 4)) % 4
        padded = data_bytes + b"\x00" * pad
        bv = {"buffer": 0, "byteOffset": byte_offset, "byteLength": len(data_bytes)}
        if target is not None: bv["target"] = target
        bv_idx = len(buffer_views); buffer_views.append(bv); bin_chunks.append(padded); byte_offset += len(padded)
        return bv_idx
    total_verts = total_tris = 0
    for m in meshes:
        pos = np.ascontiguousarray(m["positions"], dtype=np.float32)
        nrm = np.ascontiguousarray(m["normals"], dtype=np.float32)
        uv  = np.ascontiguousarray(m["uvs"], dtype=np.float32)
        col = np.ascontiguousarray(m["colors"], dtype=np.float32)
        idx = np.ascontiguousarray(m["indices"], dtype=np.uint32)
        total_verts += len(pos); total_tris += len(idx) // 3
        bv_pos, bv_nrm, bv_uv, bv_col, bv_idx = append_buffer(pos.tobytes(), 34962), append_buffer(nrm.tobytes(), 34962), append_buffer(uv.tobytes(), 34962), append_buffer(col.tobytes(), 34962), append_buffer(idx.tobytes(), 34963)
        acc_pos = len(accessors); accessors.append({"bufferView": bv_pos, "componentType": 5126, "count": len(pos), "type": "VEC3", "min": pos.min(axis=0).tolist(), "max": pos.max(axis=0).tolist()})
        acc_nrm = len(accessors); accessors.append({"bufferView": bv_nrm, "componentType": 5126, "count": len(nrm), "type": "VEC3"})
        acc_uv  = len(accessors); accessors.append({"bufferView": bv_uv,  "componentType": 5126, "count": len(uv),  "type": "VEC2"})
        acc_col = len(accessors); accessors.append({"bufferView": bv_col, "componentType": 5126, "count": len(col), "type": "VEC3"})
        acc_idx = len(accessors); accessors.append({"bufferView": bv_idx, "componentType": 5125, "count": len(idx), "type": "SCALAR", "min": [int(idx.min())], "max": [int(idx.max())]})
        mesh_idx = len(gltf_meshes)
        gltf_meshes.append({"name": m["name"], "primitives": [{"attributes": {"POSITION": acc_pos, "NORMAL": acc_nrm, "TEXCOORD_0": acc_uv, "COLOR_0": acc_col}, "indices": acc_idx, "material": m["material"]}]})
        gltf_nodes.append({"name": m["name"], "mesh": mesh_idx})
    bin_body = b"".join(bin_chunks)
    gltf = {"asset": {"version": "2.0", "generator": "IsleOfTheDead-3D-Sculptor-v3"}, "scene": 0, "scenes": [{"name": "IsleOfTheDead", "nodes": list(range(len(gltf_nodes)))}], "nodes": gltf_nodes, "meshes": gltf_meshes, "materials": materials, "accessors": accessors, "bufferViews": buffer_views, "buffers": [{"byteLength": len(bin_body)}]}
    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    json_bytes += b" " * ((4 - (len(json_bytes) % 4)) % 4)
    total_length = 12 + 8 + len(json_bytes) + 8 + len(bin_body)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, total_length))
        f.write(struct.pack("<I4s", len(json_bytes), b"JSON")); f.write(json_bytes)
        f.write(struct.pack("<I4s", len(bin_body), b"BIN\x00")); f.write(bin_body)
    print(f"Exported {out_path}: {len(meshes)} nodes, {total_verts:,} verts, {total_tris:,} tris, {os.path.getsize(out_path)/1024/1024:.2f} MB")

if __name__ == "__main__":
    meshes, materials = build_scene()
    export_glb(meshes, materials, "/workspace/isle-of-the-dead-3d-world/public/assets/isle_of_the_dead.glb")
