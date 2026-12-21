"""Screen / webcam vision. Captures an image, asks a vision model, returns the answer
as text (the Live model then speaks it)."""
from __future__ import annotations

import io

from ._util import log, vision


def _grab_screen() -> bytes:
    from PIL import Image
    try:
        import mss
        with mss.mss() as sct:
            mon = sct.monitors[1]
            shot = sct.grab(mon)
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    except Exception:
        try:
            import pyautogui
            img = pyautogui.screenshot().convert("RGB")
        except Exception:
            from PIL import ImageGrab
            img = ImageGrab.grab().convert("RGB")
    img.thumbnail((1600, 1600))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def _grab_camera() -> bytes:
    import time
    import cv2
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        raise RuntimeError("no webcam found")
    try:
        for _ in range(8):  # let auto-exposure settle
            cap.read()
            time.sleep(0.05)
        ok, frame = cap.read()
        if not ok:
            raise RuntimeError("webcam returned no frame")
        ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
        return jpg.tobytes()
    finally:
        cap.release()


def screen_process(parameters=None, response=None, player=None, session_memory=None, **_) -> str:
    p = parameters or {}
    angle = (p.get("angle") or "screen").lower()
    question = (p.get("text") or "Describe what you see.").strip()
    try:
        log(player, f"SYS: looking at the {'camera' if angle.startswith('cam') else 'screen'}…")
        img = _grab_camera() if angle.startswith("cam") else _grab_screen()
        return vision(
            f"{question}\n\nAnswer in 2-4 plain spoken sentences. Read exact text where relevant. No markdown.",
            img, "image/jpeg")
    except Exception as e:
        return f"I couldn't look: {e}"
