# # utils/draw_annotations.py

# import supervision as sv
# from supervision.draw.color import Color

# # Initialize annotators
# ellipse_annotator = sv.EllipseAnnotator(
#     color=sv.ColorPalette.from_hex(['#00BFFF', '#FF1493', '#FFD700']),
#     thickness=2
# )

# triangle_annotator = sv.TriangleAnnotator(
#     color=sv.Color.from_hex('#FFD700'),
#     base=25,
#     height=21,
#     outline_thickness=1
# )

# BALL_ID = 0  # Define ball class ID

# def draw_annotations(frame, detections, use_kalman=False):
#     """
#     Annotate frame with ellipse for players and triangle for the ball.

#     Args:
#         frame: The video frame.
#         detections: A supervision.Detections object.

#     Returns:
#         Annotated frame.
#     """
#     # Change only ball color if it's from Kalman prediction
#     if use_kalman:
#         triangle_annotator.color = Color.from_hex("#00FF00")  # Green for predicted ball
#     else:
#         triangle_annotator.color = Color.from_hex("#FFD700")  # Yellow for detected ball

#     # Detect and pad ball
#     ball_detections = detections[detections.class_id == BALL_ID]
#     ball_detections.xyxy = sv.pad_boxes(xyxy=ball_detections.xyxy, px=10)

#     # Detect players (not ball), apply NMS
#     other_detections = detections[detections.class_id != BALL_ID]
#     other_detections = other_detections.with_nms(threshold=0.5, class_agnostic=True)
#     other_detections.class_id -= 1  # Adjust class IDs

#     # Annotate
#     annotated_frame = frame.copy()
#     annotated_frame = ellipse_annotator.annotate(scene=annotated_frame, detections=other_detections)
#     annotated_frame = triangle_annotator.annotate(scene=annotated_frame, detections=ball_detections)

#     return annotated_frame


# draw_annotations.py
import cv2
import numpy as np

# Define colors
TEAM_A_COLOR = (0, 255, 0)       # Green
TEAM_B_COLOR = (0, 0, 255)       # Red
BALL_MODEL_COLOR = (255, 255, 0) # Cyan (ball detected by model)
BALL_KALMAN_COLOR = (255, 0, 255) # Magenta (ball predicted by Kalman)

def draw_annotations(frame, frame_players, tracked_players, kin, pid_manager, 
                     ball_detections, player_detections, use_kalman, draw_ids=True, draw_trail=True):
    """
    frame: original video frame
    frame_players: list of dicts with player_id, team_id, coordinates
    tracked_players: supervision Detections with tracker IDs
    kin: PlayerKinematics instance
    pid_manager: PersistentIDManager instance
    ball_detections: ball detection (Detections)
    player_detections: players detection (Detections)
    use_kalman: True if ball is predicted by Kalman
    """

    annotated_frame = frame.copy()

    # ----------- Draw ball -----------
    if len(ball_detections) > 0:
        x1, y1, x2, y2 = ball_detections.xyxy[0].astype(int)
        if use_kalman:
            color = BALL_KALMAN_COLOR
        else:
            color = BALL_MODEL_COLOR
        cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), color, 2)
        cv2.putText(annotated_frame, "Ball", (x1, max(10, y1 - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2, cv2.LINE_AA)

    # ----------- Draw players -----------
    for dct in frame_players:
        sid = dct["player_id"]
        team_id = dct["team_id"]
        (cx, cy) = dct["player_coordinates"]

        # Get bbox from tracked_players
        tid = None
        for i in range(len(tracked_players)):
            tid_i = int(tracked_players.tracker_id[i])
            if pid_manager.tid_to_sid.get(tid_i) == sid:
                tid = tid_i
                x1, y1, x2, y2 = tracked_players.xyxy[i]
                break
        else:
            continue

        # Choose team color
        if team_id == "A":
            color = TEAM_A_COLOR
        elif team_id == "B":
            color = TEAM_B_COLOR
        else:
            color = (200, 200, 200)  # Unknown

        cv2.rectangle(annotated_frame, (int(x1), int(y1)), (int(x2), int(y2)), color, 2)

        # Speed & distance info
        d = kin._data.get(sid)
        if d is not None:
            spd = d["ema_mps"]
            dist = d["cum_m"]
            label = f"ID:{sid} {spd:.2f} m/s {dist:.1f} m"
        else:
            label = f"ID:{sid}"

        font, scale, thick = cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2
        (tw, th), _ = cv2.getTextSize(label, font, scale, thick)
        ytop = max(25, int(y1))
        cv2.rectangle(annotated_frame, (int(x1), ytop - th - 8),
                      (int(x1) + tw + 6, ytop), (255, 255, 255), -1)
        cv2.putText(annotated_frame, label, (int(x1) + 3, ytop - 4),
                    font, scale, (0, 0, 0), thick, cv2.LINE_AA)

        # Trail
        if draw_trail and d is not None and d["trail"]:
            pts = d["trail"]
            for j in range(1, len(pts)):
                x_prev, y_prev, _ = pts[j-1]
                x_cur, y_cur, _ = pts[j]
                cv2.line(annotated_frame, (int(x_prev), int(y_prev)), (int(x_cur), int(y_cur)), color, 2)

    return annotated_frame
