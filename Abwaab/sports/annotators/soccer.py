from __future__ import annotations

import numpy as np
import cv2


def _as_bgr(color) -> tuple[int, int, int]:
    # Accept tuple/list, supervision Color, or hex-ish strings.
    if color is None:
        return (0, 255, 0)
    if isinstance(color, (tuple, list)) and len(color) >= 3:
        return (int(color[0]), int(color[1]), int(color[2]))
    # supervision Color has .as_bgr() or .bgr
    if hasattr(color, "as_bgr"):
        try:
            c = color.as_bgr()
            return (int(c[0]), int(c[1]), int(c[2]))
        except Exception:
            pass
    if hasattr(color, "bgr"):
        try:
            c = color.bgr
            return (int(c[0]), int(c[1]), int(c[2]))
        except Exception:
            pass
    return (0, 255, 0)


def draw_pitch(config, width: int = 800, height: int = 520, line_color=(0, 120, 0), bg_color=(0, 80, 0)):
    """Return a simple pitch canvas.

    This is only for visualization; geometry is approximate.
    """
    img = np.zeros((height, width, 3), dtype=np.uint8)
    img[:, :] = _as_bgr(bg_color)

    lc = _as_bgr(line_color)
    cv2.rectangle(img, (10, 10), (width - 10, height - 10), lc, 2)
    cv2.line(img, (width // 2, 10), (width // 2, height - 10), lc, 2)
    cv2.circle(img, (width // 2, height // 2), int(min(width, height) * 0.12), lc, 2)
    return img


def draw_points_on_pitch(config, points: np.ndarray, face_color=None, edge_color=None, radius: int = 4, pitch=None):
    """Draw points on a pitch canvas and return it."""
    if pitch is None:
        pitch = draw_pitch(config)

    img = pitch
    pts = np.asarray(points, dtype=np.float32).reshape(-1, 2)

    h, w = img.shape[:2]
    L = float(getattr(config, "length", 10500.0))
    W = float(getattr(config, "width", 6800.0))

    fc = _as_bgr(face_color)
    ec = _as_bgr(edge_color)

    for x, y in pts:
        px = int(10 + (x / max(L, 1.0)) * (w - 20))
        py = int(10 + (y / max(W, 1.0)) * (h - 20))
        cv2.circle(img, (px, py), int(radius), fc, -1)
        cv2.circle(img, (px, py), int(radius), ec, 1)

    return img
