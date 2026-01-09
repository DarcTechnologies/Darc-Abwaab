# pip install ultralytics opencv-python
# import cv2
# from ultralytics import YOLO

# # ========= Config =========
# MODEL_PATH = "/home/paperspace/Awab-Project/runs/detect/train7/weights/best.pt"   # your YOLOv8 weights trained on {player, ball}
# IMAGE_PATH = "/home/paperspace/Awab-Project/check.png"    # your kickoff image (png/jpg)
# OUT_PATH   = "kickoff_annotated.jpg"

# CONF, IOU  = 0.25, 0.5
# DIVIDER_OFFSET = 0           # shift midline if your stitch center is off (+right / -left pixels)

# # Colors (BGR)
# TEAM1_COLOR = (40, 170, 255)  # right side → Team 1
# TEAM2_COLOR = (80, 220, 100)  # left  side → Team 2
# LINE_COLOR  = (200, 200, 200)

# def draw_label(img, x, y, label, color):
#     """Draw a filled label box + text."""
#     font = cv2.FONT_HERSHEY_SIMPLEX
#     scale, thickness = 0.6, 2
#     (tw, th), _ = cv2.getTextSize(label, font, scale, thickness)
#     cv2.rectangle(img, (x, y - th - 8), (x + tw + 6, y), color, -1)
#     cv2.putText(img, label, (x + 3, y - 4), font, scale, (0,0,0), thickness, cv2.LINE_AA)

# def main():
#     # Load model + resolve 'player' class id
#     model = YOLO(MODEL_PATH)
#     names = {int(k): v for k, v in model.names.items()}
#     try:
#         player_cid = [k for k, v in names.items() if v.lower() == "player"][0]
#     except IndexError:
#         raise ValueError(f"'player' class not found in model.names: {names}")

#     # Read image + divider
#     img = cv2.imread(IMAGE_PATH)
#     if img is None:
#         raise FileNotFoundError(f"Couldn't read image: {IMAGE_PATH}")
#     h, w = img.shape[:2]
#     divider_x = w / 2.0 + DIVIDER_OFFSET

#     # Predict
#     res = model.predict(img, conf=CONF, iou=IOU, verbose=False)[0]
#     if res.boxes is None or len(res.boxes) == 0:
#         print("No detections.")
#         return

#     xyxy = res.boxes.xyxy.cpu().numpy()
#     cls  = res.boxes.cls.cpu().numpy().astype(int)
#     conf = res.boxes.conf.cpu().numpy()

#     # Keep only players and compute centers
#     players = []  # each: {"bb":[x1,y1,x2,y2], "cx":..., "conf":...}
#     for bb, cid, c in zip(xyxy, cls, conf):
#         if cid != player_cid:
#             continue
#         x1, y1, x2, y2 = map(float, bb.tolist())
#         cx = (x1 + x2) / 2.0
#         players.append({"bb":[x1,y1,x2,y2], "cx":cx, "conf":float(c)})

#     if not players:
#         print("No players found.")
#         return

#     # Sort left→right to assign per-image IDs (for display only)
#     players.sort(key=lambda p: p["cx"])

#     # Draw vertical midline
#     cv2.line(img, (int(divider_x), 0), (int(divider_x), h-1), LINE_COLOR, 2)
#     draw_label(img, int(divider_x)+6, 24, "midline", LINE_COLOR)

#     # Assign teams, draw, and print dicts
#     for i, p in enumerate(players, start=1):
#         x1, y1, x2, y2 = map(int, p["bb"])
#         cx = p["cx"]
#         team = 1 if cx >= divider_x else 2
#         color = TEAM1_COLOR if team == 1 else TEAM2_COLOR

#         # box + label
#         cv2.rectangle(img, (x1, y1), (x2, y2), color, 2)
#         draw_label(img, x1, max(25, y1), f"id:{i} T{team}", color)

#         # print dictionary line
#         print({"team": team, "player_id": i, "stats": {}})

#     # Save annotated image
#     cv2.imwrite(OUT_PATH, img)
#     print(f"Saved → {OUT_PATH}")

# if __name__ == "__main__":
#     main()






# code now

# def assign_teams(all_frames_tracking, ball_positions, fps, kickoff_time_s):
#     """
#     Assign teams based on player positions relative to the ball
#     ~3 seconds after video start (kickoff).
#     Left of the ball = Team A, right of the ball = Team B.
#     Assignment remains fixed for the full match.
#     """
#     kickoff_frame = int(kickoff_time_s * fps)

#     # Try to find ball near kickoff
#     ball_xy = ball_positions.get(kickoff_frame, None)

#     if ball_xy is None:
#         # Search ±5 seconds around kickoff
#         search_range = int(4 * fps)
#         for offset in range(1, search_range):
#             if kickoff_frame - offset in ball_positions and ball_positions[kickoff_frame - offset] is not None:
#                 ball_xy = ball_positions[kickoff_frame - offset]
#                 kickoff_frame -= offset
#                 break
#             if kickoff_frame + offset in ball_positions and ball_positions[kickoff_frame + offset] is not None:
#                 ball_xy = ball_positions[kickoff_frame + offset]
#                 kickoff_frame += offset
#                 break

#     # Still not found → fallback to first available
#     if ball_xy is None:
#         valid_positions = [pos for pos in ball_positions.values() if pos is not None]
#         if not valid_positions:
#             raise ValueError("Ball not detected at all → cannot assign teams.")
#         ball_xy = valid_positions[0]

#     bx, _ = ball_xy
#     player_team_map = {}

#     # ✅ Update `all_frames_tracking` directly
#     if kickoff_frame < len(all_frames_tracking):
#         for frame_data in all_frames_tracking[kickoff_frame]:
#             pid, bbox = frame_data["player_id"], frame_data["player_coordinates"]
#             cx, cy = bbox

#             if cx < bx:
#                 player_team_map[pid] = "A"
#             else:
#                 player_team_map[pid] = "B"

#     # ✅ Assign teams to every frame based on the fixed map
#     for frame in all_frames_tracking:
#         for player in frame:
#             pid = player["player_id"]
#             if pid in player_team_map:
#                 player["team_id"] = player_team_map[pid]

#     return all_frames_tracking


# def assign_teams(all_frames_tracking, ball_positions, fps, kickoff_time_s, frame_width=2286):
#     print("assign_teams")
#     """
#     Assign teams based on positions at kickoff.
#     - If ball is available: left of ball = Team A, right of ball = Team B.
#     - If ball not seen: fallback to field midline (frame_width/2).
#     Teams remain fixed for the full match.
#     """
#     kickoff_frame = 20 #int(kickoff_time_s * fps)

#     # --- Try to get ball near kickoff ---
#     ball_xy = ball_positions.get(kickoff_frame, None)
#     if ball_xy is None:
#         search_range = int(4 * fps)
#         for offset in range(1, search_range + 1):
#             if kickoff_frame - offset in ball_positions and ball_positions[kickoff_frame - offset] is not None:
#                 ball_xy = ball_positions[kickoff_frame - offset]
#                 break
#             if kickoff_frame + offset in ball_positions and ball_positions[kickoff_frame + offset] is not None:
#                 ball_xy = ball_positions[kickoff_frame + offset]
#                 break

#     # --- Divider ---
#     if ball_xy is not None:
#         bx, _ = ball_xy
#     else:
#         bx = frame_width / 2  # fallback to exact midline (1143 for 2286px)

#     # --- Build player->team map from kickoff frame ---
#     player_team_map = {}
#     if kickoff_frame < len(all_frames_tracking):
#         for frame_data in all_frames_tracking[kickoff_frame]:
#             pid, (cx, cy) = frame_data["player_id"], frame_data["player_coordinates"]
#             player_team_map[pid] = "A" if cx < bx else "B"

#     # --- Assign teams across all frames ---
#     for frame in all_frames_tracking:
#         for player in frame:
#             pid, (cx, cy) = player["player_id"], player["player_coordinates"]
#             if pid in player_team_map:
#                 player["team_id"] = player_team_map[pid]
#             else:
#                 player["team_id"] = "A" if cx < bx else "B"

#     return all_frames_tracking



# def assign_teams(all_frames_tracking, ball_positions, fps, kickoff_time_s, frame_width=2286, sample_frames=50):
#     print("assigning teams")
#     """
#     Assign teams based on average positions near kickoff.
#     - If ball is available: left of ball = Team A, right of ball = Team B.
#     - If ball not seen: fallback to field midline (frame_width/2).
#     Teams remain fixed for the full match.
#     """

#     kickoff_frame = int(kickoff_time_s * fps)
#     num_frames = len(all_frames_tracking)

#     # --- Try to get ball near kickoff ---
#     ball_xy = ball_positions.get(kickoff_frame, None)
#     if ball_xy is None:
#         search_range = int(4 * fps)
#         for offset in range(1, search_range + 1):
#             if kickoff_frame - offset in ball_positions and ball_positions[kickoff_frame - offset] is not None:
#                 ball_xy = ball_positions[kickoff_frame - offset]
#                 break
#             if kickoff_frame + offset in ball_positions and ball_positions[kickoff_frame + offset] is not None:
#                 ball_xy = ball_positions[kickoff_frame + offset]
#                 break

#     # --- Divider ---
#     if ball_xy is not None:
#         bx, _ = ball_xy
#     else:
#         bx = frame_width / 2  # fallback midline

#     # --- Collect average x per player over sample frames ---
#     player_x = {}
#     start = max(0, kickoff_frame - sample_frames // 2)
#     end = min(num_frames, kickoff_frame + sample_frames // 2)

#     for f in range(start, end):
#         for player in all_frames_tracking[f]:
#             pid, (cx, cy) = player["player_id"], player["player_coordinates"]
#             if pid not in player_x:
#                 player_x[pid] = []
#             player_x[pid].append(cx)

#     # Average positions
#     player_avg_x = {pid: sum(xs) / len(xs) for pid, xs in player_x.items()}

#     # --- Build player -> team map ---
#     player_team_map = {}
#     for pid, avg_x in player_avg_x.items():
#         player_team_map[pid] = "A" if avg_x < bx else "B"

#     # --- Assign teams across all frames ---
#     for frame in all_frames_tracking:
#         for player in frame:
#             pid, (cx, cy) = player["player_id"], player["player_coordinates"]
#             if pid in player_team_map:
#                 player["team_id"] = player_team_map[pid]
#             else:
#                 # unseen player fallback
#                 player["team_id"] = "A" if cx < bx else "B"

#     return all_frames_tracking

def assign_teams(all_frames_tracking, ball_positions, fps, kickoff_time_s, frame_width=2286):
    print("assign_teams")
    """
    Assign teams based on positions at kickoff.
    - If ball is available: left of ball = Team A, right of ball = Team B.
    - If ball not seen: fallback to field midline (frame_width/2).
    Teams remain fixed for the full match.
    """
    kickoff_frame = 1 #int(kickoff_time_s * fps)

    # # --- Try to get ball near kickoff ---
    # ball_xy = ball_positions.get(kickoff_frame, None)
    # if ball_xy is None:
    #     search_range = int(4 * fps)
    #     for offset in range(1, search_range + 1):
    #         if kickoff_frame - offset in ball_positions and ball_positions[kickoff_frame - offset] is not None:
    #             ball_xy = ball_positions[kickoff_frame - offset]
    #             break
    #         if kickoff_frame + offset in ball_positions and ball_positions[kickoff_frame + offset] is not None:
    #             ball_xy = ball_positions[kickoff_frame + offset]
    #             break

    # --- Divider ---
    # if ball_xy is not None:
    #     bx, _ = ball_xy
    # else:
    bx = frame_width / 2  # fallback to exact midline (1143 for 2286px)

    # --- Build player->team map from kickoff frame ---
    player_team_map = {}
    if kickoff_frame < len(all_frames_tracking):
        for frame_data in all_frames_tracking[kickoff_frame]:
            pid, (cx, cy) = frame_data["player_id"], frame_data["player_coordinates"]
            player_team_map[pid] = "A" if cx < bx else "B"

    # --- Assign teams across all frames ---
    for frame in all_frames_tracking:
        for player in frame:
            pid, (cx, cy) = player["player_id"], player["player_coordinates"]
            if pid in player_team_map:
                player["team_id"] = player_team_map[pid]
            else:
                player["team_id"] = "A" if cx < bx else "B"

    return all_frames_tracking