import cv2
import numpy as np
import supervision as sv
from sports.configs.soccer import SoccerPitchConfiguration
from sports.common.view import ViewTransformer
from sports.annotators.soccer import draw_pitch, draw_points_on_pitch

# ==============================
# 1. Config
# ==============================
CONFIG = SoccerPitchConfiguration()

CONFIG.goal_box_width =1500
CONFIG.penalty_box_width =3700
CONFIG.penalty_box_length =1950
CONFIG.centre_circle_radius=800

# ==============================
# 2. Left-side correspondences
# ==============================
# pitch_left = np.array([
#     CONFIG.vertices[0],
#     CONFIG.vertices[5],
#     CONFIG.vertices[13],
#     CONFIG.vertices[16],
    
#     # CONFIG.vertices[9],
#     # CONFIG.vertices[10],
#     # CONFIG.vertices[11],
#     # CONFIG.vertices[12],
    
#     CONFIG.vertices[14],
#     CONFIG.vertices[15],
#     CONFIG.vertices[30],
#     CONFIG.vertices[31],
# ], dtype=np.float32)

# frame_left = np.array([
#     (599, 139),
#     (4, 521),
#     (1133, 92),
#     (1120, 1200),
    
#     # (502, 200),
#     # (646, 181),
#     # (350, 400),
#     # (222, 385),
    
#     (1141, 164),
#     (1144, 323),
#     (960, 232),
#     (1323, 234),
# ], dtype=np.float32)
pitch_left = np.array([
    CONFIG.vertices[0],   # top-left corner
    CONFIG.vertices[5],   # bottom-left corner
    CONFIG.vertices[13],  # top half-way line (L/2,0)
    CONFIG.vertices[16],  # bottom half-way line (L/2,W)

    CONFIG.vertices[9],   # left penalty box - inner top edge
    # CONFIG.vertices[10],  # left penalty box - aligned with goal box top
    # CONFIG.vertices[11],  # left penalty box - aligned with goal box bottom
    CONFIG.vertices[12],  # left penalty box - inner bottom edge

    CONFIG.vertices[14],  # centre circle top
    CONFIG.vertices[15],  # centre circle bottom
    CONFIG.vertices[30],  # centre circle left
    CONFIG.vertices[31],  # centre circle right
], dtype=np.float32)

# ==============================
# Frame reference (pixel) points
# ==============================
frame_left = np.array([
    (640, 130),   # left top
    (44, 550),     # left bottom
    (1140, 110),   # top midpoint
    (1160, 1500),  # bottom midpoint

    (540, 230),   # left pen top
    # (646, 181),   # left pen right-top
    # (350, 400),   # left pen right-bottom
    (260, 410),   # left pen bottom

    (1141, 124),  # circle top
    (1144, 330),  # circle bottom
    (1020, 165),   # circle left
    (1430, 200),  # circle right
], dtype=np.float32)

left_transformer = ViewTransformer(source=frame_left, target=pitch_left)

# ==============================
# 3. Right-side correspondences
# ==============================
# pitch_right = np.array([
#     CONFIG.vertices[24],
#     CONFIG.vertices[29],
#     CONFIG.vertices[13],
#     CONFIG.vertices[16],
    
#     CONFIG.vertices[17],
#     CONFIG.vertices[18],
#     CONFIG.vertices[19],
#     CONFIG.vertices[20],
    
#     CONFIG.vertices[14],
#     CONFIG.vertices[15],
#     CONFIG.vertices[30],
#      CONFIG.vertices[31],
# ], dtype=np.float32)

# frame_right = np.array([
#     (1610, 130), # TR corner
#     (2150, 560), # BR corner
#     (1133, 108),  # top half-way line
#     (1110, 1100),# bottom half-way line
#     (1753, 190), # right penalty box inner top
#     (1630, 177), # right penalty box aligned top
#     (1936, 388), # right penalty box aligned bottom
#     (2035, 395), # right penalty box inner bottom
#     (1141, 164), # centre circle top
#     (1144, 323), # centre circle bottom
#     (960, 232),  # centre circle left
#     (1323, 234), # centre circle right 
# ], dtype=np.float32)
pitch_right = np.array([
    CONFIG.vertices[24],
    CONFIG.vertices[29],
    CONFIG.vertices[13],
    CONFIG.vertices[16],
    
    CONFIG.vertices[17],
    CONFIG.vertices[18],
    CONFIG.vertices[19],
    CONFIG.vertices[20],
    
    CONFIG.vertices[14],
    CONFIG.vertices[15],
    CONFIG.vertices[30],
    CONFIG.vertices[31],
], dtype=np.float32)

frame_right = np.array([
    (1590, 120), # TR corner
    (2250, 550), # BR corner
    (1080, 80),  # top half-way line
    (1110, 1200),# bottom half-way line
    (1753, 220), # right penalty box inner top
    (1630, 210), # right penalty box aligned top
    (1936, 388), # right penalty box aligned bottom
    (2035, 395), # right penalty box inner bottom
    (1141, 90), # centre circle top
    (1144, 390), # centre circle bottom
    (960, 150),  # centre circle left
    (1323, 150), # centre circle right
], dtype=np.float32)

right_transformer = ViewTransformer(source=frame_right, target=pitch_right)


# ==============================
# 4. Frame processing function
# ==============================
import cv2
import numpy as np
import supervision as sv
from sports.annotators.soccer import draw_pitch, draw_points_on_pitch

# def pitch_transformation(frame, detections, ball, W, H):
#     """
#     Args:
#         frame: Original frame (numpy array).
#         detections: list[dict] with keys:
#             - "player_id": unique ID for the player
#             - "team_id": team assignment (e.g. "A", "B")
#             - "player_coordinates": (x, y) bottom-center point in frame
#         ball: supervision.Detections (ball detections) or [] if none
#         W, H: frame dimensions
#     Returns:
#         dict with:
#             - combined: annotated frame (original + pitch view side by side)
#             - projected_players: list of dicts with sid, team_id, and pitch coordinates
#             - projected_ball: (x, y) pitch coordinates of ball or None
#     """

#     # --- Collect player points
#     player_points, sids, team_ids = [], [], []
#     for dct in detections:
#         sid = dct["player_id"]
#         team_id = dct["team_id"]
#         x1, y1, x2, y2 = dct["bbox"]

#         cx = (x1 + x2) / 2
#         cy = y2  # bottom-center y


#         sids.append(sid)
#         team_ids.append(team_id)
#         player_points.append([cx, cy])

#     player_points = np.array(player_points, dtype=np.float32) if player_points else np.empty((0, 2))

#     # --- Ball point
#     ball_points = []
#     if ball is not None and len(ball) > 0:
#         x1, y1, x2, y2 = ball.xyxy[0].astype(int)
#         cx = int((x1 + x2) / 2)
#         cy = int(y2)
#         ball_points.append([cx, cy])
#     ball_points = np.array(ball_points, dtype=np.float32) if ball_points else np.empty((0, 2))

#     # --- Projection function
#     midpoint_x = W // 2
#     def project_points(points):
#         if len(points) == 0:
#             return np.empty((0, 2))
#         left_mask = points[:, 0] < midpoint_x
#         right_mask = ~left_mask
#         projected = np.zeros_like(points, dtype=np.float32)
#         if np.any(left_mask):
#             projected[left_mask] = left_transformer.transform_points(points[left_mask])
#         if np.any(right_mask):
#             projected[right_mask] = right_transformer.transform_points(points[right_mask])
#         return projected

#     pitch_players_xy = project_points(player_points)
#     pitch_ball_xy = project_points(ball_points)

#     # --- Annotate original frame
#     annotated_frame = frame.copy()

#     # Ball bbox
#     if ball is not None and len(ball) > 0:
#         cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), (0, 255, 255), 2)
#         cv2.putText(annotated_frame, "Ball", (x1, y1 - 5),
#                     cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)

#     # Players
#     for dct in detections:
#         cx, cy = dct["player_coordinates"]
#         sid = dct["player_id"]
#         team_id = dct["team_id"]

#         color = (255, 0, 0) if team_id == "A" else (0, 0, 255) if team_id == "B" else (0, 255, 0)
#         cv2.circle(annotated_frame, (int(cx), int(cy)), 8, color, -1)
#         cv2.putText(annotated_frame, f"ID:{sid}", (int(cx), int(cy) - 10),
#                     cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

#     # --- Annotate pitch view
#     pitch_view = draw_pitch(CONFIG)

#     if len(pitch_ball_xy) > 0:
#         pitch_view = draw_points_on_pitch(CONFIG, pitch_ball_xy,
#                                           face_color=sv.Color.WHITE,
#                                           edge_color=sv.Color.BLACK,
#                                           radius=8, pitch=pitch_view)

#     for pt, team_id, sid in zip(pitch_players_xy, team_ids, sids):
#         face_color = sv.Color.from_hex("0000FF") if team_id == "A" else \
#                      sv.Color.from_hex("FF0000") if team_id == "B" else \
#                      sv.Color.from_hex("00FF00")
#         pitch_view = draw_points_on_pitch(CONFIG, np.array([pt]),
#                                           face_color=face_color,
#                                           edge_color=sv.Color.BLACK,
#                                           radius=14,
#                                           pitch=pitch_view)
#         cv2.putText(pitch_view, f"ID:{sid}", (int(pt[0]), int(pt[1]) - 15),
#                     cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 2)

#     pitch_view = cv2.resize(pitch_view, (W, H))
#     combined = np.concatenate([annotated_frame, pitch_view], axis=1)

#     # --- Return structure
#     return {
#         "combined": combined,
#         "projected_players": [
#             {"sid": sid, "team_id": team_id, "pitch_xy": tuple(pt)}
#             for sid, team_id, pt in zip(sids, team_ids, pitch_players_xy)
#         ],
#         "projected_ball": tuple(pitch_ball_xy[0]) if len(pitch_ball_xy) > 0 else None
#     }

import cv2
import numpy as np
import supervision as sv
from sports.annotators.soccer import draw_pitch, draw_points_on_pitch

# def pitch_transformation(frame, detections, ball, W, H):
#     """
#     Args:
#         frame: Original frame (numpy array)
#         detections: list[dict] with keys:
#             - "player_id": unique ID for the player
#             - "team_id": team assignment (e.g. "A", "B")
#             - "bbox": [x1, y1, x2, y2] player bbox
#         ball: supervision.Detections (ball detections) or [] if none
#         W, H: frame dimensions
#     Returns:
#         dict with:
#             - combined: annotated frame (original + pitch view side by side)
#             - projected_players: list of dicts with sid, team_id, and pitch coordinates
#             - projected_ball: (x, y) pitch coordinates of ball or None
#     """

#     midpoint_x = W // 2

#     # --- Collect player points
#     player_points, sids, team_ids = [], [], []
#     for dct in detections:
#         sid = dct["player_id"]
#         team_id = dct["team_id"]
#         x1, y1, x2, y2 = dct["bbox"]

#         cx = (x1 + x2) / 2
#         cy = y2  # bottom-center

#         sids.append(sid)
#         team_ids.append(team_id)
#         player_points.append([cx, cy])

#     player_points = np.array(player_points, dtype=np.float32) if player_points else np.empty((0, 2))

#     # --- Ball point
#     ball_points = []
#     if ball is not None and len(ball) > 0:
#         x1, y1, x2, y2 = ball.xyxy[0].astype(int)
#         cx = int((x1 + x2) / 2)
#         cy = int(y2)
#         ball_points.append([cx, cy])
#     ball_points = np.array(ball_points, dtype=np.float32) if ball_points else np.empty((0, 2))

#     # --- Project players/ball onto pitch
#     def project_points(points):
#         if len(points) == 0:
#             return np.empty((0, 2))
#         left_mask = points[:, 0] < midpoint_x
#         right_mask = ~left_mask
#         print(midpoint_x)
#         print(left_mask)
#         projected = np.zeros_like(points, dtype=np.float32)
#         if np.any(left_mask):
#             projected[left_mask] = left_transformer.transform_points(points[left_mask])
#         if np.any(right_mask):
#             projected[right_mask] = right_transformer.transform_points(points[right_mask])
#         return projected

#     pitch_players_xy = project_points(player_points)
#     pitch_ball_xy = project_points(ball_points)

#     # --- Transform pitch vertices for verification overlay
#     pitch_all_points = np.array(CONFIG.vertices, dtype=np.float32)
#     frame_left_vertices = left_transformer.transform_points(pitch_all_points)
#     frame_right_vertices = right_transformer.transform_points(pitch_all_points)

#     # --- Annotate original frame with virtual pitch vertices
#     annotated_frame = frame.copy()

#     # Draw left-side vertices
#     for pt in frame_left_vertices:
#         if pt[0] < midpoint_x:
#             cv2.circle(annotated_frame, (int(pt[0]), int(pt[1])), 5, (0, 255, 255), -1)  # yellow

#     # Draw right-side vertices
#     for pt in frame_right_vertices:
#         if pt[0] >= midpoint_x:
#             cv2.circle(annotated_frame, (int(pt[0]), int(pt[1])), 5, (255, 0, 255), -1)  # magenta

#     # --- Draw players
#     for dct in detections:
#         cx, cy = (dct["bbox"][0] + dct["bbox"][2]) / 2, dct["bbox"][3]
#         sid = dct["player_id"]
#         team_id = dct["team_id"]
#         color = (255, 0, 0) if team_id == "A" else (0, 0, 255) if team_id == "B" else (0, 255, 0)
#         cv2.circle(annotated_frame, (int(cx), int(cy)), 8, color, -1)
#         cv2.putText(annotated_frame, f"ID:{sid}", (int(cx), int(cy) - 10),
#                     cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

#     # --- Draw ball
#     if ball is not None and len(ball) > 0:
#         x1, y1, x2, y2 = ball.xyxy[0].astype(int)
#         cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), (0, 255, 255), 2)
#         cv2.putText(annotated_frame, "Ball", (x1, y1 - 5),
#                     cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)

#     # --- Draw pitch view
#     pitch_view = draw_pitch(CONFIG)

#     # Draw players on pitch
#     for pt, team_id, sid in zip(pitch_players_xy, team_ids, sids):
#         face_color = sv.Color.from_hex("0000FF") if team_id == "A" else \
#                      sv.Color.from_hex("FF0000") if team_id == "B" else \
#                      sv.Color.from_hex("00FF00")
#         pitch_view = draw_points_on_pitch(CONFIG, np.array([pt]),
#                                           face_color=face_color,
#                                           edge_color=sv.Color.BLACK,
#                                           radius=14,
#                                           pitch=pitch_view)
#         cv2.putText(pitch_view, f"ID:{sid}", (int(pt[0]), int(pt[1]) - 15),
#                     cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 2)

#     # Draw ball on pitch
#     if len(pitch_ball_xy) > 0:
#         pitch_view = draw_points_on_pitch(CONFIG, pitch_ball_xy,
#                                           face_color=sv.Color.WHITE,
#                                           edge_color=sv.Color.BLACK,
#                                           radius=8,
#                                           pitch=pitch_view)

#     # Resize pitch view to match frame height
#     pitch_view = cv2.resize(pitch_view, (W, H))

#     # Combine original annotated frame with pitch view
#     combined = np.concatenate([annotated_frame, pitch_view], axis=1)

#     return {
#         "combined": combined,
#         "projected_players": [
#             {"sid": sid, "team_id": team_id, "pitch_xy": tuple(pt)}
#             for sid, team_id, pt in zip(sids, team_ids, pitch_players_xy)
#         ],
#         "projected_ball": tuple(pitch_ball_xy[0]) if len(pitch_ball_xy) > 0 else None
#     }


import numpy as np

def compute_ball_possession(pitch_players_xy, sids, pitch_ball_xy, threshold=800):
    """
    Determines which player (if any) has possession of the ball.

    Args:
        pitch_players_xy: np.ndarray of shape (N, 2) with player positions (cm, pitch coords).
        sids: list of player IDs corresponding to pitch_players_xy.
        pitch_ball_xy: np.ndarray of shape (1, 2) with ball position, or empty if no ball.
        threshold: max distance (cm) to consider ball under possession.

    Returns:
        possession_player: player_id of closest player to ball (or None if too far).
        possession_points: dict {sid: [ (bx, by), ... ] } storing ball points for heatmap.
    """
    possession_player = None
    possession_points = {sid: [] for sid in sids}

    if len(pitch_ball_xy) > 0 and len(pitch_players_xy) > 0:
        bx, by = pitch_ball_xy[0]
        distances = np.linalg.norm(pitch_players_xy - np.array([bx, by]), axis=1)

        min_idx = np.argmin(distances)
        min_dist = distances[min_idx]

        if min_dist < threshold:
            possession_player = sids[min_idx]
            possession_points[possession_player].append((bx, by))

    return possession_player, possession_points



def pitch_transformation(frame, detections, ball, W, H, possession_threshold=750):
    """
    Args:
        frame: Original frame (numpy array)
        detections: list[dict] with keys:
            - "player_id": unique ID for the player
            - "team_id": team assignment (e.g. "A", "B")
            - "bbox": [x1, y1, x2, y2] player bbox
        ball: supervision.Detections (ball detections) or [] if none
        W, H: frame dimensions
        possession_threshold: max distance (cm) for possession
    Returns:
        dict with:
            - combined: annotated frame (original + pitch view side by side)
            - projected_players: list of dicts with sid, team_id, and pitch coordinates
            - projected_ball: (x, y) pitch coordinates of ball or None
            - possession_player: player_id who has ball (or None)
            - possession_points: {sid: [(bx, by), ...]} for possession heatmap
    """

    midpoint_x = W // 2

    # --- Collect player points
    player_points, sids, team_ids = [], [], []
    for dct in detections:
        sid = dct["player_id"]
        team_id = dct["team_id"]
        x1, y1, x2, y2 = dct["bbox"]

        cx = (x1 + x2) / 2
        cy = y2  # bottom-center

        sids.append(sid)
        team_ids.append(team_id)
        player_points.append([cx, cy])

    player_points = np.array(player_points, dtype=np.float32) if player_points else np.empty((0, 2))

    # --- Ball point
    ball_points = []
    if ball is not None and len(ball) > 0:
        x1, y1, x2, y2 = ball.xyxy[0].astype(int)
        cx = int((x1 + x2) / 2)
        cy = int(y2)
        ball_points.append([cx, cy])
    ball_points = np.array(ball_points, dtype=np.float32) if ball_points else np.empty((0, 2))

    # --- Project players/ball onto pitch
    def project_points(points):
        if len(points) == 0:
            return np.empty((0, 2))
        left_mask = points[:, 0] < midpoint_x
        right_mask = ~left_mask
        projected = np.zeros_like(points, dtype=np.float32)
        if np.any(left_mask):
            projected[left_mask] = left_transformer.transform_points(points[left_mask])
        if np.any(right_mask):
            projected[right_mask] = right_transformer.transform_points(points[right_mask])
        return projected

    pitch_players_xy = project_points(player_points)
    pitch_ball_xy = project_points(ball_points)

    # --- Ball possession
    possession_player = None
    possession_points = {sid: [] for sid in sids}
    if len(pitch_ball_xy) > 0 and len(pitch_players_xy) > 0:
        bx, by = pitch_ball_xy[0]
        distances = np.linalg.norm(pitch_players_xy - np.array([bx, by]), axis=1)
        min_idx = np.argmin(distances)
        min_dist = distances[min_idx]
        if min_dist < possession_threshold:
            possession_player = sids[min_idx]
            possession_points[possession_player].append((bx, by))

    # --- Transform pitch vertices for verification overlay
    pitch_all_points = np.array(CONFIG.vertices, dtype=np.float32)
    frame_left_vertices = left_transformer.transform_points(pitch_all_points)
    frame_right_vertices = right_transformer.transform_points(pitch_all_points)

    # --- Annotate original frame with virtual pitch vertices
    annotated_frame = frame.copy()

    # Draw left-side vertices
    for pt in frame_left_vertices:
        if pt[0] < midpoint_x:
            cv2.circle(annotated_frame, (int(pt[0]), int(pt[1])), 5, (0, 255, 255), -1)  # yellow

    # Draw right-side vertices
    for pt in frame_right_vertices:
        if pt[0] >= midpoint_x:
            cv2.circle(annotated_frame, (int(pt[0]), int(pt[1])), 5, (255, 0, 255), -1)  # magenta

    # --- Draw players
    for dct in detections:
        cx, cy = (dct["bbox"][0] + dct["bbox"][2]) / 2, dct["bbox"][3]
        sid = dct["player_id"]
        team_id = dct["team_id"]
        color = (255, 0, 0) if team_id == "A" else (0, 0, 255) if team_id == "B" else (0, 255, 0)
        cv2.circle(annotated_frame, (int(cx), int(cy)), 8, color, -1)
        cv2.putText(annotated_frame, f"ID:{sid}", (int(cx), int(cy) - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

    # --- Draw ball
    if ball is not None and len(ball) > 0:
        x1, y1, x2, y2 = ball.xyxy[0].astype(int)
        cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), (0, 255, 255), 2)
        cv2.putText(annotated_frame, "Ball", (x1, y1 - 5),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)

    # --- Draw pitch view
    pitch_view = draw_pitch(CONFIG)

    # Draw players on pitch
    for pt, team_id, sid in zip(pitch_players_xy, team_ids, sids):
        face_color = sv.Color.from_hex("0000FF") if team_id == "A" else \
                     sv.Color.from_hex("FF0000") if team_id == "B" else \
                     sv.Color.from_hex("00FF00")
        pitch_view = draw_points_on_pitch(CONFIG, np.array([pt]),
                                          face_color=face_color,
                                          edge_color=sv.Color.BLACK,
                                          radius=14,
                                          pitch=pitch_view)
        cv2.putText(pitch_view, f"ID:{sid}", (int(pt[0]), int(pt[1]) - 15),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 2)

    # Draw ball on pitch
    if len(pitch_ball_xy) > 0:
        pitch_view = draw_points_on_pitch(CONFIG, pitch_ball_xy,
                                          face_color=sv.Color.WHITE,
                                          edge_color=sv.Color.BLACK,
                                          radius=8,
                                          pitch=pitch_view)

    # --- Draw specific static pitch points with offset
    highlight_vertices = [CONFIG.vertices[18], CONFIG.vertices[19]]
    highlight_vertices = np.array(highlight_vertices, dtype=np.float32)

    # Apply vertical offset (up by 100 pixels)
    offset = np.array([+1100, 0], dtype=np.float32)
    highlight_vertices_offset = highlight_vertices + offset

    # Draw them on pitch view
    for i, pt in enumerate(highlight_vertices_offset):
        pitch_view = draw_points_on_pitch(CONFIG, np.array([pt]),
                                        face_color=sv.Color.from_hex("FFFF00"),  # Yellow
                                        edge_color=sv.Color.BLACK,
                                        radius=10,
                                        pitch=pitch_view)
        cv2.putText(pitch_view, f"V{i+9}", (int(pt[0]), int(pt[1]) - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 2)
    # --- Draw vertices 17 and 20 (without offset) in white
    for idx in [9, 12]:
        pt = CONFIG.vertices[idx]
        pitch_view = draw_points_on_pitch(CONFIG, np.array([pt]),
                                        face_color=sv.Color.WHITE,
                                        edge_color=sv.Color.BLACK,
                                        radius=10,
                                        pitch=pitch_view)
        cv2.putText(pitch_view, f"V{idx}", (int(pt[0]), int(pt[1]) - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 2)


    # Resize pitch view to match frame height
    pitch_view = cv2.resize(pitch_view, (W, H))

    # Combine original annotated frame with pitch view
    combined = np.concatenate([annotated_frame, pitch_view], axis=1)
    # if sid ==2 :
    #     print(team_id)
    return {
        "combined": combined,
        "projected_players": [
            {"sid": sid, "team_id": team_id, "pitch_xy": tuple(pt)}
            for sid, team_id, pt in zip(sids, team_ids, pitch_players_xy)
        ],
        "projected_ball": tuple(pitch_ball_xy[0]) if len(pitch_ball_xy) > 0 else None,
        "possession_events": [
        {"sid": sid, "team_id": team_id, "pitch_xy": tuple(pt)}
        for sid, team_id, pt in zip(sids, team_ids, pitch_players_xy)
        if sid in possession_points and possession_points[sid]
        for pt in possession_points[sid]
    ]
    }



import cv2
import numpy as np

# def generate_heatmap(points, pitch_shape, sigma=30, normalize=True):
#     """
#     Generate a heatmap given a list of (x, y) points.
#     """
#     H, W = pitch_shape
#     heatmap = np.zeros((H, W), dtype=np.float32)

#     for (x, y) in points:
#         x, y = int(x), int(y)
#         if 0 <= x < W and 0 <= y < H:
#             heatmap[y, x] += 1

#     # Blur to make density smoother
#     heatmap = cv2.GaussianBlur(heatmap, (0, 0), sigma)

#     if normalize and heatmap.max() > 0:
#         heatmap = (heatmap / heatmap.max()) * 255
#     return heatmap.astype(np.uint8)


#with padding 
import cv2
import numpy as np

def generate_heatmap(points, pitch_shape, sigma=30, normalize=True, padding=50):
    """
    Generate a heatmap that shrinks by `padding` pixels on all sides.
    The final heatmap matches the original pitch size, but is drawn only
    in the inner region (actual pitch area).
    """
    H, W = pitch_shape

    # Create full-size heatmap (to match pitch for overlay)
    full_heatmap = np.zeros((H, W), dtype=np.float32)

    # Create inner heatmap (actual pitch region)
    inner_H, inner_W = H - 2 * padding, W - 2 * padding
    inner_heatmap = np.zeros((inner_H, inner_W), dtype=np.float32)

    # Shift points inward by removing padding
    for (x, y) in points:
        x_shifted = int(x) - padding
        y_shifted = int(y) - padding
        if 0 <= x_shifted < inner_W and 0 <= y_shifted < inner_H:
            inner_heatmap[y_shifted, x_shifted] += 1

    # Smooth inner region
    inner_heatmap = cv2.GaussianBlur(inner_heatmap, (0, 0), sigma)

    # Normalize
    if normalize and inner_heatmap.max() > 0:
        inner_heatmap = (inner_heatmap / inner_heatmap.max()) * 255

    # Paste the inner heatmap back into the full size image
    full_heatmap[padding:padding + inner_H, padding:padding + inner_W] = inner_heatmap

    return full_heatmap.astype(np.uint8)



# def normalize_points(points, pitch_shape):
#     """
#     Normalize pitch coordinates (cm) into image pixel coordinates.
#     """
#     H, W = pitch_shape
#     normed = []
#     for (x, y) in points:
#         # clamp within pitch limits
#         x = max(0, min(x, CONFIG.length))
#         y = max(0, min(y, CONFIG.width))

#         px = int(x / CONFIG.length * (W - 1))
#         py = int(y / CONFIG.width * (H - 1))
#         normed.append((px, py))
#     return normed
def normalize_points(points, pitch_shape, padding=50):
    """
    Normalize pitch coordinates (cm) into image pixel coordinates,
    mapping them into the playable area (shrinked by `padding` on all sides).
    """
    H, W = pitch_shape
    inner_W = W - 2 * padding
    inner_H = H - 2 * padding

    normed = []
    for (x, y) in points:
        # Clamp within pitch dimensions (in cm)
        x = max(0, min(x, CONFIG.length))
        y = max(0, min(y, CONFIG.width))

        # Map physical pitch -> inner playable region
        px = int(padding + (x / CONFIG.length) * (inner_W - 1))
        py = int(padding + (y / CONFIG.width)  * (inner_H - 1))

        normed.append((px, py))

    return normed

def overlay_heatmap_on_pitch(points, alpha=0.6, sigma=30):
    """
    Create a heatmap from pitch-coordinates points (in cm)
    and overlay it on the drawn pitch.

    Supports:
      - [(x, y), (x, y), ...]
      - [((x, y), team_id), ...]
    """

    if points and isinstance(points[0], tuple) and len(points[0]) == 2 and isinstance(points[0][0], (tuple, list)):
        points = [pt for pt, _ in points]

    # ✅ Keep only valid 2D points
    points = [p for p in points if isinstance(p, (tuple, list)) and len(p) == 2]

    # draw pitch (clean background)
    pitch = draw_pitch(CONFIG)
    H, W = pitch.shape[:2]

    # normalize from cm -> pixel coords
    # print(points)
    pixel_points = normalize_points(points, (H, W))

    # generate grayscale heatmap
    heatmap = generate_heatmap(pixel_points, (H, W), sigma=sigma)

    # convert to colormap
    heatmap_color = cv2.applyColorMap(heatmap, cv2.COLORMAP_JET)

    # overlay
    overlay = cv2.addWeighted(heatmap_color, alpha, pitch, 1 - alpha, 0)
    return overlay



# def create_team_heatmaps(possession_heatmaps, alpha=0.6, sigma=30):
#     """
#     Create ball possession heatmaps for each TEAM (excluding ball),
#     with normalized intensity so both team heatmaps are visually comparable.

#     Args:
#         possession_heatmaps (dict): {sid: [((x, y), team_id), ...]} possession events 
#         alpha (float): transparency for overlay.
#         sigma (int): gaussian blur for smoothness.

#     Returns:
#         dict: {team_id: overlay_image}
#     """
#     from collections import defaultdict
#     team_possession_points = defaultdict(list)

#     # --- Group all player points by team ---
#     for sid, events in possession_heatmaps.items():
#         for pt, team_id in events:
#             if team_id and team_id != "Unknown":
#                 team_possession_points[team_id].append(pt)

#     team_heatmaps = {}
#     pitch = draw_pitch(CONFIG)
#     H, W = pitch.shape[:2]

#     # --- Step 1: Generate raw heatmaps for each team ---
#     raw_heatmaps = {}
#     for team_id, points in team_possession_points.items():
#         if not points:
#             continue
#         pixel_points = normalize_points(points, (H, W))
#         raw_heatmaps[team_id] = generate_heatmap(pixel_points, (H, W), sigma=sigma).astype(np.float32)

#     if not raw_heatmaps:
#         return {}

#     # --- Step 2: Find global max (for fair scaling) ---
#     global_max = max(np.max(hm) for hm in raw_heatmaps.values())
#     if global_max == 0:
#         global_max = 1.0

#     # --- Step 3: Normalize each team heatmap using global max ---
#     for team_id, heatmap in raw_heatmaps.items():
#         normalized = (heatmap / global_max * 255).clip(0, 255).astype(np.uint8)
#         heatmap_color = cv2.applyColorMap(normalized, cv2.COLORMAP_JET)
#         overlay = cv2.addWeighted(heatmap_color, alpha, pitch, 1 - alpha, 0)
#         team_heatmaps[team_id] = overlay

#     return team_heatmaps
def create_team_heatmaps(player_heatmaps, alpha=0.6, sigma=30):
    """
    Create fair team heatmaps based on player positions with per-player normalization.
    This prevents one static player (like GK) from dominating the visualization.
    """
    from collections import defaultdict
    team_heatmaps = defaultdict(lambda: np.zeros_like(draw_pitch(CONFIG)[:, :, 0], dtype=np.float32))
    pitch = draw_pitch(CONFIG)
    H, W = pitch.shape[:2]

    # --- Create normalized heatmap for each player ---
    for sid, events in player_heatmaps.items():
        if not events:
            continue

        points = [pt for pt, team_id in events if team_id and team_id != "Unknown"]
        if not points:
            continue

        team_id = events[0][1]
        pixel_points = normalize_points(points, (H, W))
        heatmap = generate_heatmap(pixel_points, (H, W), sigma=sigma).astype(np.float32)

        # ✅ Normalize per player
        max_val = np.max(heatmap)
        if max_val > 0:
            heatmap /= max_val

        # ✅ Add to team heatmap
        team_heatmaps[team_id] += heatmap

    # --- Normalize final team maps and visualize ---
    final_outputs = {}
    for team_id, heatmap in team_heatmaps.items():
        max_val = np.max(heatmap)
        if max_val > 0:
            heatmap = (heatmap / max_val * 255).astype(np.uint8)

        heatmap_color = cv2.applyColorMap(heatmap, cv2.COLORMAP_JET)
        overlay = cv2.addWeighted(heatmap_color, alpha, pitch, 1 - alpha, 0)
        final_outputs[team_id] = overlay

    return final_outputs




def create_possession_heatmaps(possession_heatmaps, alpha=0.6, sigma=30):
    """
    Create ball possession heatmaps for each player.

    Args:
        possession_heatmaps (dict): {sid: [((x, y), team_id), ...]} 
                                    possession events with pitch coordinates (cm) and team_id
        alpha (float): transparency for overlay
        sigma (int): gaussian blur for smoothness

    Returns:
        dict: {sid: overlay_image} where overlay_image is the heatmap overlay on pitch
    """
    player_possession_maps = {}

    for sid, events in possession_heatmaps.items():
        if not events:
            continue

        # ✅ extract only (x, y) points, ignore team_id
        points = [pt for pt, _ in events]

        # draw pitch background
        pitch = draw_pitch(CONFIG)
        H, W = pitch.shape[:2]

        # normalize possession points (cm -> pixels)
        pixel_points = normalize_points(points, (H, W))

        # generate grayscale heatmap
        heatmap = generate_heatmap(pixel_points, (H, W), sigma=sigma)

        # convert grayscale -> color
        heatmap_color = cv2.applyColorMap(heatmap, cv2.COLORMAP_JET)

        # overlay on pitch
        overlay = cv2.addWeighted(heatmap_color, alpha, pitch, 1 - alpha, 0)

        player_possession_maps[sid] = overlay

    return player_possession_maps



import json
import numpy as np

def calculate_possession_stats(possession_heatmaps, output_json):
    """
    Calculate possession stats for players and teams.

    Args:
        possession_heatmaps (dict): {sid: [(pitch_xy, team_id), ...]} 
                                    possession events for each player.
        output_json (str): file path to save stats as JSON.

    Returns:
        dict: possession stats.
    """
    stats = {
        "players": {},
        "teams": {}
    }

    # --- Count all touches across all players
    total_touches = sum(len(events) for events in possession_heatmaps.values())

    # --- Player stats
    for sid, events in possession_heatmaps.items():
        if not events:
            continue

        touches = len(events)
        # unpack pitch_xy and team_id separately
        points = [pt for pt, _team in events]
        team_ids = [team for _pt, team in events]

        # most common team_id (in case of any mixups)
        team_id = max(set(team_ids), key=team_ids.count) if team_ids else "Unknown"

        avg_x, avg_y = np.mean(points, axis=0) if points else (None, None)

        stats["players"][sid] = {
            "team_id": team_id,
            "touches": touches,
            "possession_pct": (touches / total_touches) * 100 if total_touches > 0 else 0,
            "avg_location": (float(avg_x), float(avg_y)) if avg_x is not None else None
        }

        # --- Team accumulation
        if team_id not in stats["teams"]:
            stats["teams"][team_id] = {"touches": 0, "possession_pct": 0.0}
        stats["teams"][team_id]["touches"] += touches

    # --- Compute team percentages
    team_total_touches = sum(team["touches"] for team in stats["teams"].values())
    for team_id, team_data in stats["teams"].items():
        team_data["possession_pct"] = (
            (team_data["touches"] / team_total_touches) * 100 if team_total_touches > 0 else 0
        )

    # --- Save JSON
    with open(output_json, "w") as f:
        json.dump(stats, f, indent=4)

    return stats

def create_team_possession_heatmaps(possession_heatmaps, alpha=0.6, sigma=30):
    """
    Create ball possession heatmaps for each team.

    Args:
        possession_heatmaps (dict): {sid: [((x, y), team_id), ...]} 
        alpha (float): transparency for overlay
        sigma (int): gaussian blur for smoothness

    Returns:
        dict: {team_id: overlay_image} where overlay_image is the heatmap overlay on pitch
    """
    team_points = {}

    # ✅ Collect points for each team
    for events in possession_heatmaps.values():
        for (pt, team_id) in events:
            if team_id not in team_points:
                team_points[team_id] = []
            team_points[team_id].append(pt)

    team_heatmaps = {}
    for team_id, points in team_points.items():
        if not points:
            continue

        # draw pitch
        pitch = draw_pitch(CONFIG)
        H, W = pitch.shape[:2]

        # normalize
        pixel_points = normalize_points(points, (H, W))

        # generate heatmap
        heatmap = generate_heatmap(pixel_points, (H, W), sigma=sigma)
        heatmap_color = cv2.applyColorMap(heatmap, cv2.COLORMAP_JET)

        # overlay on pitch
        overlay = cv2.addWeighted(heatmap_color, alpha, pitch, 1 - alpha, 0)
        team_heatmaps[team_id] = overlay

    return team_heatmaps