"""CPU (numpy) port of the "Star Panel Tunnel" WebGL fragment shader (Originkit).

A camera flies down an endless polygonal tunnel whose walls carry a grid of emissive
panels. Most are dark, some glow blue/violet, a few flash white-cyan, sparks sit on the
grid vertices. Ported from the GLSL one-to-one (same hashes, same constants) so it looks
like the original, but runs anywhere PyQt runs — no OpenGL needed. It renders at a small
internal resolution and the UI scales it up, which also gives the soft glow.

Pure numpy: importable and testable without Qt.
"""
from __future__ import annotations

import math
import threading
import time

import numpy as np

F = np.float32

# Baked "tuned" values from the original component + its purple preset.
ADV = dict(
    vanish=(0.5, 0.5), turn=111 * math.pi / 180, focal=0.38, fly=1.89, cols=27, depth_aspect=1.39, gap=0.0,
    shares=(0.22, 0.24, 0.04, 0.20), flash_s=0.4, hold_s=0.6,
    dim=(0x0B, 0x2A, 0x78), deep=(0x05, 0x0B, 0x1E), hot=(0x8F, 0xE6, 0xFF), flash=(0xEA, 0xF8, 0xFF),
    spark=(255, 255, 255), fog=0.08, near_dim=0.12, grad=0.35, spark_share=0.10, spark_size=0.06,
    crease=0.70, edge_soft=0.20, exposure=1.10, sides=4,
)
BG = (0x01, 0x02, 0x0A)
BASE = (0x38, 0x06, 0xB9)      # preset baseColor
ACCENT = (0xAC, 0x22, 0xF4)    # preset accentColor
CLOCK_RATE = 9 / 50            # preset speed 9 of 50


def _c(rgb):
    return np.array(rgb, dtype=F) / F(255)


def _fract(x):
    return x - np.floor(x)


def _ss(e0, e1, x):
    d = np.asarray(e1 - e0, dtype=F)
    d = np.where(d == 0, F(1e-6), d)
    t = np.clip((x - e0) / d, 0, 1)
    return t * t * (3 - 2 * t)


def _h21(px, py):
    a = _fract(px * F(0.1031))
    b = _fract(py * F(0.1031))
    c = a
    d = a * (b + F(33.33)) + b * (c + F(33.33)) + c * (a + F(33.33))
    return _fract(((a + d) + (b + d)) * (c + d))


def _mix(a, b, t):
    return a + (b - a) * t


def _fwidth(g):
    dx = np.abs(np.diff(g, axis=1, append=g[:, -1:]))
    dy = np.abs(np.diff(g, axis=0, append=g[-1:, :]))
    return dx + dy


def _panel(ix, iy, ep, P):
    r = _h21(ix + ep * F(17.13), iy + ep * F(3.71))
    r2 = _h21(ix * F(1.37) + ep * F(5.31) + F(41.0), iy * F(1.37) + ep * F(11.97) + F(41.0))
    fl = 0.4 + 1.2 * P["flicker"]
    sx, sy, sz, _ = ADV["shares"]
    hot, cy, dm = sz * fl, sy * fl, sx
    m_hot = r < hot
    m_lit = (~m_hot) & (r < hot + cy)
    m_dim = (~m_hot) & (~m_lit) & (r < hot + cy + dm)
    r2c = r2[..., None]
    c_hot = _mix(P["hot"], P["flash"], (r2 * F(0.6))[..., None])
    c_lit = _mix(P["base"], P["accent"], _ss(F(0.3), F(1.0), r2)[..., None]) * \
        _mix(F(0.8), F(1.15), _h21(iy + ep * F(1.7), ix + ep * F(1.7)))[..., None]
    c_dim = _mix(P["dim"], P["base"] * F(0.45), r2c * F(0.5)) * _mix(F(0.55), F(1.0), r2c)
    c_dark = P["deep"] * _mix(F(0.3), F(0.85), r2c)
    col = np.where(m_hot[..., None], c_hot, np.where(m_lit[..., None], c_lit, np.where(m_dim[..., None], c_dim, c_dark)))
    lit = np.where(m_hot, F(1.0), np.where(m_lit, F(0.8), np.where(m_dim, F(0.15), F(0.0))))
    return col.astype(F), lit.astype(F)


def render(W: int, H: int, t: float, base=BASE, accent=ACCENT, flicker: float = 0.5, glow: float = 0.6) -> np.ndarray:
    """Return an (H, W, 3) uint8 frame at time t seconds."""
    P = dict(base=_c(base), accent=_c(accent), dim=_c(ADV["dim"]), deep=_c(ADV["deep"]), hot=_c(ADV["hot"]),
             flash=_c(ADV["flash"]), flicker=flicker)
    bg, spark = _c(BG), _c(ADV["spark"])
    with np.errstate(all="ignore"):
        fx = np.broadcast_to((np.arange(W, dtype=F) + F(0.5))[None, :], (H, W))
        fy = np.broadcast_to((np.arange(H, dtype=F) + F(0.5))[:, None], (H, W))
        vpx, vpy = ADV["vanish"]
        qx, qy = (fx - F(vpx * W)) / F(H), (fy - F(vpy * H)) / F(H)
        r = np.maximum(np.hypot(qx, qy), F(1e-4))
        sides = float(ADV["sides"])
        sw = 2 * math.pi / sides
        a = np.arctan2(qy, qx) - F(ADV["turn"])
        raw = np.floor(a / F(sw) + F(0.5))
        la = a - raw * F(sw)
        sec = np.mod(raw, F(sides))
        d = np.maximum(r * np.cos(la), F(1e-4))
        z = F(ADV["focal"]) / d
        half_w = math.tan(math.pi / sides)
        wu = np.tan(la)
        pitch_u = 2 * half_w / ADV["cols"]
        pitch_z = max(pitch_u * ADV["depth_aspect"], 1e-4)
        zz = z + F(t * ADV["fly"])
        g = np.stack([(wu + F(half_w)) / F(pitch_u), zz / F(pitch_z)], axis=-1)
        gx, gy = g[..., 0], g[..., 1]
        wx, wy = _fwidth(gx), _fwidth(gy)
        wm = np.maximum(wx, wy)

        ix, iy = np.floor(gx), np.floor(gy)
        fxr, fyr = gx - ix, gy - iy
        cix, ciy = ix + sec * F(97.0), iy

        blur = _ss(F(0.3), F(0.85), wm)
        near = 1 - _ss(F(0.5), F(1.6), z)
        ewx = F(0.5) * np.minimum(wx, F(0.5)) + F(ADV["edge_soft"] * 0.25) * near
        ewy = F(0.5) * np.minimum(wy, F(0.5)) + F(ADV["edge_soft"] * 0.25) * near
        hb = 0.5 - ADV["gap"] * 0.5
        cx, cy_ = np.abs(fxr - F(0.5)), np.abs(fyr - F(0.5))
        mask = (1 - _ss(F(hb) - ewx, F(hb) + ewx, cx)) * (1 - _ss(F(hb) - ewy, F(hb) + ewy, cy_))

        hc = _h21(cix + F(7.0), ciy + F(7.0))
        hold = max(ADV["hold_s"], 0.05)
        e = F(t / hold) + hc * F(7.0)
        ep = np.floor(e)
        tr = _ss(F(0.0), F(0.05 / hold), _fract(e))
        c0, l0 = _panel(cix, ciy, ep - 1, P)
        c1, l1 = _panel(cix, ciy, ep, P)
        pc = _mix(c0, c1, tr[..., None])
        lit = _mix(l0, l1, tr)

        band = _mix(F(0.65), F(1.0), _h21(np.floor(cix / F(4.0)) + F(3.3), np.floor(ciy / F(5.0)) + F(3.3)))
        pc = pc * band[..., None]

        # flash clusters
        kx, ky = np.floor(ix / F(5.0)) + sec * F(31.0), np.floor(iy / F(6.0))
        Pk = 1.6
        kph = F(t / Pk) + _h21(kx + F(9.1), ky + F(9.1))
        kep = np.floor(kph)
        kon = (F(ADV["shares"][3] * (0.4 + 1.2 * flicker)) >= _h21(kx + kep * F(7.31), ky + kep * F(7.31))).astype(F)
        kt = _fract(kph) * F(Pk / max(ADV["flash_s"], 0.05))
        env = _ss(F(0.0), F(0.25), kt) * (1 - _ss(F(0.625), F(1.0), kt))
        incl = (_h21(cix * F(0.71) + kep, ciy * F(0.71) + kep) >= F(0.45)).astype(F)
        fl = kon * env * incl
        pc = _mix(pc, _mix(P["hot"], P["flash"], _ss(F(0.3), F(0.8), fl)[..., None]), fl[..., None])
        lit = np.maximum(lit, fl)

        # depth lighting
        zf = np.maximum(z - F(1.0), F(0.0))
        fog_p = np.exp(-zf * F(ADV["fog"]))
        fog_s = np.exp(-zf * F(ADV["fog"] * 0.5))
        near_d = _mix(F(1 - ADV["near_dim"]), F(1.0), _ss(F(0.45), F(1.5), z))
        grad = 1 + F(ADV["grad"]) * (fyr - F(0.5)) * (F(0.4) + lit)
        cd = (F(half_w) - np.abs(wu)) / F(pitch_u)
        crease_k = _mix(F(1 - ADV["crease"]), F(1.0), _ss(F(0.0), F(1.2), cd))

        core = 1 + F(0.25) * lit * (1 - _ss(F(0.0), F(hb), np.maximum(cx, cy_)))
        panel = pc * (grad * core * near_d * fog_p * crease_k)[..., None]
        beam = bg + P["deep"] * F(0.12) * fog_p[..., None]
        col = _mix(beam, panel, mask[..., None])
        dd = np.hypot(np.maximum(cx - F(hb), F(0.0)), np.maximum(cy_ - F(hb), F(0.0)))
        col = col + pc * (lit * F(glow * 1.6) * np.exp(-dd * F(11.0)) * (1 - mask) * fog_p * near_d * crease_k)[..., None]

        fill = (1 - ADV["gap"]) ** 2
        mean_p = P["deep"] * F(0.5) + P["dim"] * F(ADV["shares"][0]) + \
            _mix(P["base"], P["accent"], F(0.4)) * F(ADV["shares"][1] * 0.8)
        avg = _mix(beam, mean_p * fog_p[..., None], F(fill))
        col = _mix(col, avg, blur[..., None])

        # sparks on grid vertices
        gcx, gcy = np.floor(gx + F(0.5)), np.floor(gy + F(0.5))
        fvx, fvy = gx - gcx, gy - gcy
        sx_, sy_ = gcx + sec * F(97.0), gcy
        hs = _h21(sx_ * F(1.31) + F(3.7), sy_ * F(1.31) + F(3.7))
        crease_near = 1 - _ss(F(0.0), F(2.0), cd)
        cond = hs < F(ADV["spark_share"]) * (1 + 2 * crease_near)
        if cond.any():
            tick = np.floor(F(t * 2.0) + hs * F(9.0)) * F(3.1)
            tw = (_h21(sx_ + tick, sy_ + tick) <= F(0.75)).astype(F)
            rad = np.maximum(F(ADV["spark_size"]), wm)
            d2 = (fvx * fvx + fvy * fvy) / (rad * rad)
            sc = np.exp(-d2 * F(2.0))
            halo = F(0.35) * np.exp(-np.sqrt(d2) * F(1.2))
            add = (spark * sc[..., None] + P["accent"] * halo[..., None]) * (tw * fog_s * (1 - blur * F(0.5)) * F(1.1))[..., None]
            col = col + np.where(cond[..., None], add, F(0.0))

        col = np.clip(col * F(ADV["exposure"]), 0, 1)
    return np.ascontiguousarray((col[::-1] * 255).astype(np.uint8))  # GL origin is bottom-left


# ── animation thread ─────────────────────────────────────────────────────────
_MODES = {  # speed multiplier, flicker, glow, base, accent
    "idle":     (1.0, 0.50, 0.60, BASE, ACCENT),
    "thinking": (2.2, 0.70, 0.75, (0x4A, 0x10, 0xD8), (0xE8, 0x3D, 0xF2)),
    "speaking": (5.0, 0.95, 0.95, (0x52, 0x14, 0xE0), (0xC8, 0x44, 0xFF)),
    "muted":    (0.25, 0.10, 0.30, (0x5A, 0x0A, 0x1E), (0xFF, 0x33, 0x66)),
}


class TunnelAnimator:
    """Renders frames on a background thread; the UI polls latest()."""

    def __init__(self, height: int = 112, fps: float = 14.0) -> None:
        self.height, self.fps, self.aspect = height, fps, 1.3
        self.mode = "idle"
        self.paused = False
        self._frame: tuple[int, int, int, bytes] | None = None
        self._id = 0
        self._lock = threading.Lock()
        self._running = True
        threading.Thread(target=self._run, daemon=True, name="hexed-tunnel").start()

    def set_aspect(self, aspect: float) -> None:
        self.aspect = max(0.5, min(3.0, aspect))

    def set_mode(self, mode: str) -> None:
        self.mode = mode if mode in _MODES else "idle"

    def stop(self) -> None:
        self._running = False

    def latest(self, last_id: int):
        with self._lock:
            if self._frame and self._frame[0] != last_id:
                return self._frame
        return None

    def _run(self) -> None:
        t = 0.0
        speed, flick, glw = 1.0, 0.5, 0.6
        base, acc = _c(BASE), _c(ACCENT)
        last = time.perf_counter()
        while self._running:
            start = time.perf_counter()
            if self.paused:
                time.sleep(0.25)
                last = time.perf_counter()
                continue
            dt = min(start - last, 0.25)
            last = start
            sp, fk, gl, bc, ac = _MODES[self.mode]
            k = 1 - math.exp(-dt * 3.0)
            speed += (sp - speed) * k
            flick += (fk - flick) * k
            glw += (gl - glw) * k
            base += (_c(bc) - base) * F(k)
            acc += (_c(ac) - acc) * F(k)
            t = (t + dt * CLOCK_RATE * speed) % 3600
            h = self.height
            w = max(48, min(320, int(h * self.aspect)))
            try:
                frame = render(w, h, t, base * 255, acc * 255, flick, glw)
                with self._lock:
                    self._id += 1
                    self._frame = (self._id, w, h, frame.tobytes())
            except Exception:
                time.sleep(0.5)
            time.sleep(max(0.01, 1.0 / self.fps - (time.perf_counter() - start)))


if __name__ == "__main__":  # python tunnel.py → writes tunnel_preview.png
    from PIL import Image
    t0 = time.perf_counter()
    img = render(480, 300, 7.0)
    print(f"480x300 frame in {time.perf_counter() - t0:.2f}s")
    Image.fromarray(img).resize((960, 600), Image.BICUBIC).save("tunnel_preview.png")
