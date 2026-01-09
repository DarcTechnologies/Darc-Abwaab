from __future__ import annotations

from dataclasses import dataclass, field
import numpy as np


@dataclass
class SoccerPitchConfiguration:
    """A lightweight pitch config compatible with this repo's code.

    Units: centimeters (cm). Vertex indices are provided up to 31.
    Only a subset of true soccer markings are needed by the pipeline.
    """

    # Standard pitch in cm
    length: float = 10500.0
    width: float = 6800.0

    # Default boxes in cm (can be overwritten by caller)
    goal_box_length: float = 550.0
    goal_box_width: float = 1832.0
    penalty_box_length: float = 1650.0
    penalty_box_width: float = 4032.0
    centre_circle_radius: float = 915.0

    vertices: list[np.ndarray] = field(default_factory=list)

    def __post_init__(self):
        # Build a vertex list with indices [0..31].
        # Coordinate system:
        #   x: 0..length (left goal to right goal)
        #   y: 0..width  (top touchline to bottom touchline)
        L, W = float(self.length), float(self.width)
        pbL, pbW = float(self.penalty_box_length), float(self.penalty_box_width)
        gbL, gbW = float(self.goal_box_length), float(self.goal_box_width)
        r = float(self.centre_circle_radius)

        mid_y = W / 2.0
        top_pb_y = mid_y - pbW / 2.0
        bot_pb_y = mid_y + pbW / 2.0
        top_gb_y = mid_y - gbW / 2.0
        bot_gb_y = mid_y + gbW / 2.0

        # Pre-fill 32 vertices with zeros
        v = [np.array([0.0, 0.0], dtype=np.float32) for _ in range(32)]

        # Corners
        v[0] = np.array([0.0, 0.0], dtype=np.float32)        # top-left
        v[5] = np.array([0.0, W], dtype=np.float32)          # bottom-left
        v[24] = np.array([L, 0.0], dtype=np.float32)         # top-right
        v[29] = np.array([L, W], dtype=np.float32)           # bottom-right

        # Halfway line intersections
        v[13] = np.array([L / 2.0, 0.0], dtype=np.float32)   # top halfway
        v[16] = np.array([L / 2.0, W], dtype=np.float32)     # bottom halfway

        # Left penalty box inner corners (x = pbL)
        v[9] = np.array([pbL, top_pb_y], dtype=np.float32)
        v[12] = np.array([pbL, bot_pb_y], dtype=np.float32)

        # Right penalty box inner corners (x = L - pbL)
        v[17] = np.array([L - pbL, top_pb_y], dtype=np.float32)
        v[20] = np.array([L - pbL, bot_pb_y], dtype=np.float32)

        # Provide a couple additional points used by code (goal area approximations)
        v[18] = np.array([L - gbL, top_gb_y], dtype=np.float32)
        v[19] = np.array([L - gbL, bot_gb_y], dtype=np.float32)

        # Centre circle cardinal points
        v[14] = np.array([L / 2.0, mid_y - r], dtype=np.float32)  # top
        v[15] = np.array([L / 2.0, mid_y + r], dtype=np.float32)  # bottom
        v[30] = np.array([L / 2.0 - r, mid_y], dtype=np.float32)  # left
        v[31] = np.array([L / 2.0 + r, mid_y], dtype=np.float32)  # right

        self.vertices = v
