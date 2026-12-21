"""AI blob warp avatar: a glassy, domain-warped gradient sphere (numpy, no GPU).

Same idea as the "AI blob warp" avatar (a circular Warp-shader gradient): a few palette
stops are swirled and warped over time, then lit like a bead of glass. Rendering is ~2 ms
at 144 px, on a background thread; the UI polls latest().
"""
from __future__ import annotations

import math
import threading
import time

import numpy as np


def _hex(h: str) -> np.ndarray:
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32) / 255.0


# palette stops, speed, distortion, swirl, glow
MODES = {
    "idle":     (["#7c3aed", "#ec4899", "#22d3ee", "#a78bfa"], 0.55, 0.42, 1.1, 0.55),
    "thinking": (["#f59e0b", "#ec4899", "#8b5cf6", "#fb7185"], 1.35, 0.60, 2.0, 0.75),
    "speaking": (["#c026d3", "#f472b6", "#38bdf8", "#e879f9"], 2.60, 0.80, 2.8, 1.00),
    "muted":    (["#7f1d1d", "#be123c", "#4c0519", "#9f1239"], 0.10, 0.18, 0.4, 0.25),
}

_grids: dict[int, tuple] = {}


def _grid(S: int):
    g = _grids.get(S)
    if g is None:
        lin = np.linspace(-1.0, 1.0, S, dtype=np.float32)
        xs, ys = np.meshgrid(lin, lin)
        r = np.hypot(xs, ys)
        _grids[S] = g = (xs, ys, r)
    return g


def render(S: int, t: float, colors: np.ndarray, distortion: float, swirl: float, glow: float) -> np.ndarray:
    """Return an (S, S, 4) uint8 RGBA image of the blob."""
    xs, ys, r = _grid(S)
    px = 2.0 / S
    mask = np.clip((1.0 - r) / (px * 1.6), 0.0, 1.0)

    a = swirl * (1.0 - np.minimum(r, 1.0)) * math.sin(t * 0.5) * 1.6
    ca, sa = np.cos(a), np.sin(a)
    u = xs * ca - ys * sa
    v = xs * sa + ys * ca
    for k in range(3):
        u2 = u + distortion * 0.5 * np.sin(v * (2.2 + k * 0.9) + t * (0.8 + 0.3 * k) + k * 1.7)
        v2 = v + distortion * 0.5 * np.cos(u * (2.0 + k * 0.7) - t * (0.6 + 0.25 * k) + k * 2.3)
        u, v = u2, v2

    f1 = 0.5 + 0.5 * np.sin(u * 2.6 + np.sin(v * 2.1 + t * 0.7) * 1.4 + t * 0.4)
    f2 = 0.5 + 0.5 * np.sin(v * 2.2 - u * 1.3 - t * 0.5)
    field = np.clip(0.65 * f1 + 0.35 * f2, 0.0, 0.9999)

    n = len(colors)
    pos = field * (n - 1)
    i0 = np.minimum(pos.astype(np.int32), n - 2)
    fr = (pos - i0)[..., None]
    col = colors[i0] * (1.0 - fr) + colors[i0 + 1] * fr

    # glass lighting: sphere body, soft edge darkening + bright rim, one specular blob
    z = np.sqrt(np.clip(1.0 - r * r, 0.0, 1.0))
    body = 0.72 + 0.38 * z
    edge = np.clip((r - 0.80) / 0.20, 0.0, 1.0)
    rim = (edge ** 2)[..., None]
    spec = np.exp(-(((xs + 0.38) ** 2 + (ys + 0.42) ** 2) / 0.045))[..., None] * (0.35 + 0.25 * glow)
    spec2 = np.exp(-(((xs - 0.42) ** 2 + (ys - 0.45) ** 2) / 0.10))[..., None] * 0.10
    out = col * body[..., None] * (1.0 - 0.30 * rim) + rim * 0.22 * glow + spec + spec2
    out = np.clip(out * (0.92 + 0.25 * glow), 0.0, 1.0)

    rgba = np.empty((S, S, 4), dtype=np.uint8)
    rgba[..., :3] = (out * 255).astype(np.uint8)
    rgba[..., 3] = (mask * 255).astype(np.uint8)
    return rgba


class BlobAnimator:
    """Renders frames on a background thread; the UI polls latest()."""

    def __init__(self, size: int = 144, fps: float = 20.0) -> None:
        self.size, self.fps = size, fps
        self.mode = "idle"
        self.paused = False
        self._frame: tuple[int, int, bytes] | None = None
        self._id = 0
        self._lock = threading.Lock()
        self._running = True
        threading.Thread(target=self._run, daemon=True, name="hexed-blob").start()

    def set_mode(self, mode: str) -> None:
        self.mode = mode if mode in MODES else "idle"

    def stop(self) -> None:
        self._running = False

    def latest(self, last_id: int):
        """-> (id, size, rgba bytes) when a newer frame exists, else None."""
        with self._lock:
            if self._frame and self._frame[0] != last_id:
                return self._frame[0], self.size, self._frame[2]
        return None

    def _run(self) -> None:
        t = 0.0
        pal, sp, dist, swl, glow = MODES["idle"]
        colors = np.stack([_hex(c) for c in pal])
        speed, dist_c, swirl_c, glow_c = sp, dist, swl, glow
        last = time.perf_counter()
        while self._running:
            start = time.perf_counter()
            if self.paused:
                time.sleep(0.25)
                last = time.perf_counter()
                continue
            dt = min(start - last, 0.25)
            last = start
            pal, sp, dist, swl, glow = MODES[self.mode]
            k = 1 - math.exp(-dt * 3.0)
            colors += (np.stack([_hex(c) for c in pal]) - colors) * k
            speed += (sp - speed) * k
            dist_c += (dist - dist_c) * k
            swirl_c += (swl - swirl_c) * k
            glow_c += (glow - glow_c) * k
            t = (t + dt * speed) % 3600
            try:
                img = render(self.size, t, colors, dist_c, swirl_c, glow_c)
                with self._lock:
                    self._id += 1
                    self._frame = (self._id, self.size, img.tobytes())
            except Exception:
                time.sleep(0.5)
            time.sleep(max(0.01, 1.0 / self.fps - (time.perf_counter() - start)))


if __name__ == "__main__":  # python blob.py -> blob_preview.png (4 modes side by side)
    from PIL import Image
    tiles = []
    for m, (pal, sp, dist, swl, glow) in MODES.items():
        img = render(220, 6.0, np.stack([_hex(c) for c in pal]), dist, swl, glow)
        bg = Image.new("RGBA", (240, 240), (3, 5, 8, 255))
        bg.alpha_composite(Image.fromarray(img, "RGBA"), (10, 10))
        tiles.append(bg)
    sheet = Image.new("RGBA", (960, 240))
    for i, tl in enumerate(tiles):
        sheet.paste(tl, (i * 240, 0))
    sheet.convert("RGB").save("blob_preview.png")
    t0 = time.perf_counter(); render(144, 1.0, np.stack([_hex(c) for c in MODES["idle"][0]]), 0.4, 1.0, 0.5)
    print(f"144px frame: {(time.perf_counter() - t0) * 1000:.1f} ms")
