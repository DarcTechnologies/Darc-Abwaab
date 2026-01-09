from __future__ import annotations

import numpy as np
import cv2


class ViewTransformer:
    """Simple homography-based transformer.

    Compatible with the subset used in this repo.
    """

    def __init__(self, source: np.ndarray, target: np.ndarray):
        self.source = np.asarray(source, dtype=np.float32)
        self.target = np.asarray(target, dtype=np.float32)
        if self.source.shape[0] < 4 or self.target.shape[0] < 4:
            raise ValueError("ViewTransformer requires >= 4 point correspondences")
        H, _ = cv2.findHomography(self.source, self.target, method=0)
        if H is None:
            raise ValueError("Failed to compute homography")
        self._H = H

    def transform_points(self, points: np.ndarray) -> np.ndarray:
        pts = np.asarray(points, dtype=np.float32)
        if pts.size == 0:
            return pts.reshape(0, 2)
        pts = pts.reshape(-1, 1, 2)
        out = cv2.perspectiveTransform(pts, self._H)
        return out.reshape(-1, 2)
