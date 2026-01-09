###################################################################


import cv2
from passing import compute_passes, save_per_player_passes
import csv
import json
import math
import numpy as np
import supervision as sv
from supervision import Detections
from collections import defaultdict

from typing import Optional, Tuple, List, Dict
import os
from utils.perspective_transformation import overlay_heatmap_on_pitch,generate_heatmap,create_possession_heatmaps,calculate_possession_stats
from utils.perspective_transformation import pitch_transformation
from utils.kalman_filter import BallKalmanFilter
from utils.draw_annotations import draw_annotations as draw_ann
from utils.assign_teams import assign_teams  # <-- make sure your assign_teams is in assign_teams.py
from utils.blocking import compute_blocking_stats
from utils.passing import compute_passing_stats
from utils.emit_stats import emit_all_stats_to_backend

# ===================== Config =====================
# Ball (unchanged from your previous code)
KALMAN_MISSING_THRESHOLD = 15  # don't trust Kalman after this many missing frames

# ByteTrack tuning (players only)
TRACK_KEEP_FRAMES = 300         # keep tracker IDs alive for >=60 frames (avoid drops)
TRACK_THRESH = 0.5             # detection score threshold for track updates
MATCH_THRESH = 0.8             # IoU threshold for association

# Persistent ID layer (match-long stable IDs)
REAPPEAR_WINDOW_FRAMES = 900   # how long we try to reconnect (~30s @30fps)
MAX_RELINK_DIST_RATIO = 0.06   # hard pixel gate vs frame diagonal (~6%)
MAHA_GATE_STD = 4.0            # statistical gate on Mahalanobis distance (lower = stricter)

# Outputs / drawing
DRAW_IDS = True                        # overlay stable IDs on players
SAVE_PER_FRAME_TRACKING_JSON = True    # save list[list[dict]] beside video
SAVE_PER_FRAME_TRACKING_CSV  = False   # also save CSV: frame,player_id,x,y
PIXEL_TO_METER = 0.03

# Speed smoothing
SPEED_EMA_ALPHA = 0.25

# Visuals
DRAW_TRAIL = False
TRAIL_LEN_FRAMES = 30

# CSV summary at end
SAVE_PLAYER_SUMMARY_CSV = True
# ==================================================


def _frame_diag(width: int, height: int) -> float:
    return math.hypot(width, height)


# -------------------- Motion-aware PersistentIDManager with Stickiness --------------------

class _CVKalman:
    """Constant-Velocity Kalman filter on (x, y, vx, vy)."""
    def __init__(self, x, y, dt_init=1.0):
        self.x = np.array([x, y, 0.0, 0.0], dtype=float)  # state
        self.P = np.eye(4) * 100.0                        # covariance
        self.R = np.eye(2) * 25.0                         # measurement noise (px^2)
        self.Q_base = np.diag([1.0, 1.0, 10.0, 10.0])     # process noise
        self.last_dt = dt_init

    def predict(self, dt):
        F = np.array([[1,0,dt,0],
                      [0,1,0,dt],
                      [0,0,1,0],
                      [0,0,0,1]], dtype=float)
        Q = self.Q_base * max(dt, 1e-3)
        self.x = F @ self.x
        self.P = F @ self.P @ F.T + Q
        self.last_dt = dt
        return self.x.copy(), self.P.copy()

    def update(self, z):
        # z = [x_meas, y_meas]
        H = np.array([[1,0,0,0],
                      [0,1,0,0]], dtype=float)
        y = z - (H @ self.x)
        S = H @ self.P @ H.T + self.R
        K = self.P @ H.T @ np.linalg.inv(S)
        self.x = self.x + K @ y
        I = np.eye(4)
        self.P = (I - K @ H) @ self.P
        return self.x.copy(), self.P.copy()

    def maha(self, z):
        """Mahalanobis distance of measurement z to current state."""
        H = np.array([[1,0,0,0],
                      [0,1,0,0]], dtype=float)
        innov = z - (H @ self.x)
        S = H @ self.P @ H.T + self.R
        try:
            d2 = float(innov.T @ np.linalg.inv(S) @ innov)
        except np.linalg.LinAlgError:
            d2 = float(innov.T @ np.linalg.pinv(S) @ innov)
        return np.sqrt(max(d2, 0.0))


class PersistentIDManager:
    """
    Stable, match-long IDs (no appearance):
    1) 'KEEP' step: if a detection is very close to the last known position of a SID,
       lock that match first (stickiness) to avoid A↔B swaps during collisions.
    2) Assign the remaining with Hungarian using gated Mahalanobis + pixel gates.
    """

    # --- Stickiness and gates (tune as needed) ---
    KEEP_RADIUS_RATIO = 0.025     # ~2.5% of frame diagonal (tight hold to keep IDs)
    MAHA_GATE_STD     = 4.0       # Mahalanobis gate for plausible matches
    # ---------------------------------------------

    def __init__(self, frame_w: int, frame_h: int,
                 relink_window: int = REAPPEAR_WINDOW_FRAMES,
                 max_dist_ratio: float = MAX_RELINK_DIST_RATIO,
                 gate_std: float = MAHA_GATE_STD):
        self.frame_diag = math.hypot(frame_w, frame_h)
        self.relink_window = relink_window
        self.max_link_dist = max_dist_ratio * self.frame_diag   # hard gate (px)
        self.keep_radius   = self.KEEP_RADIUS_RATIO * self.frame_diag
        self.gate_std      = gate_std
        self.sid_state = {}   # sid -> {"kf": _CVKalman, "last_seen": frame_idx}
        self.tid_to_sid = {}  # transient ByteTrack tid -> stable sid
        self.next_sid = 1
        self.last_frame_idx = None

    def _predict_all(self, frame_idx):
        """Predict all SIDs to current frame time (dt in frames)."""
        if self.last_frame_idx is None:
            dt = 1.0
        else:
            dt = max(1, frame_idx - self.last_frame_idx)
        for sid, st in self.sid_state.items():
            st["kf"].predict(dt)
        self.last_frame_idx = frame_idx

    def _hungarian(self, cost):
        # Try optimal assignment; fallback to greedy if SciPy not available
        try:
            from scipy.optimize import linear_sum_assignment
            r, c = linear_sum_assignment(cost)
            return list(zip(r.tolist(), c.tolist()))
        except Exception:
            pairs = []
            used_cols = set()
            for r in range(cost.shape[0]):
                c = int(np.argmin(cost[r]))
                if c not in used_cols:
                    pairs.append((r, c))
                    used_cols.add(c)
            return pairs

    def update(self, tracked_players: Detections, frame_idx: int):
        """
        Returns list[dict]: {"player_id": sid, "team_id": None, "player_coordinates": (cx, cy)}
        """
        out = []
        if tracked_players is None or len(tracked_players) == 0:
            return out

        # Collect detections centers and tids
        det_centers, det_tids = [], []
        for i in range(len(tracked_players)):
            tid = int(tracked_players.tracker_id[i])
            x1, y1, x2, y2 = tracked_players.xyxy[i]
            det_centers.append(((x1 + x2) / 2.0, (y1 + y2) / 2.0))
            det_tids.append(tid)
        det_centers = np.array(det_centers, dtype=float)

        # Predict all SIDs forward
        self._predict_all(frame_idx)

        # Active SIDs: recently seen
        active_sids = [sid for sid, st in self.sid_state.items()
                       if frame_idx - st["last_seen"] <= self.relink_window]

        # If no active SIDs, spawn for all detections
        if len(active_sids) == 0:
            for i, ((cx, cy), tid) in enumerate(zip(det_centers, det_tids)):
                x1, y1, x2, y2 = tracked_players.xyxy[i]
                sid = self.next_sid; self.next_sid += 1
                self.sid_state[sid] = {"kf": _CVKalman(cx, cy), "last_seen": frame_idx}
                self.tid_to_sid[tid] = sid
                out.append({
                    "player_id": sid,
                    "team_id": None,
                    "player_coordinates": (float(cx), float(cy)),
                    "bbox": [float(x1), float(y1), float(x2), float(y2)]
                })
                    
            return out

        # ---------- STEP A: KEEP existing matches inside a tight radius ----------
        # Greedily lock previous SIDs to their nearest detection within keep_radius AND gates.
        locked_sids, used_cols = set(), set()
        sid_for_col = {}

        for sid in active_sids:
            kf = self.sid_state[sid]["kf"]
            pred_x, pred_y = kf.x[0], kf.x[1]
            # find nearest detection
            best_ci, best_d = None, float("inf")
            for ci, (cx, cy) in enumerate(det_centers):
                if ci in used_cols:
                    continue
                d_px = math.hypot(cx - pred_x, cy - pred_y)
                if d_px <= self.keep_radius:
                    # also check Mahalanobis and hard link gate
                    d_maha = kf.maha(np.array([cx, cy], dtype=float))
                    if d_maha <= self.gate_std and d_px <= self.max_link_dist and d_px < best_d:
                        best_d, best_ci = d_px, ci
            if best_ci is not None:
                # lock this SID to that detection
                locked_sids.add(sid)
                used_cols.add(best_ci)
                sid_for_col[best_ci] = sid

        # ---------- STEP B: Hungarian on remaining SIDs/dets with gates ----------
        remaining_sids = [sid for sid in active_sids if sid not in locked_sids]
        remaining_cols = [ci for ci in range(len(det_centers)) if ci not in used_cols]

        if remaining_sids and remaining_cols:
            R, C = len(remaining_sids), len(remaining_cols)
            cost = np.full((R, C), 1e6, dtype=float)
            for ri, sid in enumerate(remaining_sids):
                kf = self.sid_state[sid]["kf"]
                for cj, ci in enumerate(remaining_cols):
                    cx, cy = det_centers[ci]
                    d_px = math.hypot(cx - kf.x[0], cy - kf.x[1])
                    if d_px > self.max_link_dist:
                        continue
                    d_maha = kf.maha(np.array([cx, cy], dtype=float))
                    if d_maha <= self.gate_std:
                        # slight "stay with me" bias: smaller cost near prediction
                        cost[ri, cj] = d_maha
            pairs = self._hungarian(cost)
            for ri, cj in pairs:
                if cost[ri, cj] >= 1e5:
                    continue  # gated out
                sid = remaining_sids[ri]
                ci  = remaining_cols[cj]
                if ci in sid_for_col:
                    continue
                sid_for_col[ci] = sid

        # ---------- Update SIDs with assigned detections; unmatched dets -> new SIDs ----------
        assigned_cols = set(sid_for_col.keys())
        for ci, (cx, cy) in enumerate(det_centers):
            tid = det_tids[ci]
            x1, y1, x2, y2 = tracked_players.xyxy[ci]  # Get bounding box for the detection

            if ci in sid_for_col:
                sid = sid_for_col[ci]
                self.sid_state[sid]["kf"].update(np.array([cx, cy], dtype=float))
                self.sid_state[sid]["last_seen"] = frame_idx
            else:
                # new SID
                sid = self.next_sid
                self.next_sid += 1
                self.sid_state[sid] = {"kf": _CVKalman(cx, cy), "last_seen": frame_idx}
                
            self.tid_to_sid[tid] = sid
            out.append({
                "player_id": sid,
                "team_id": None,
                "player_coordinates": (float(cx), float(cy)),
                "bbox": [float(x1), float(y1), float(x2), float(y2)]
            })

        return out
    

# -------------------- Per-player kinematics (meters & m/s) --------------------
class PlayerKinematics:
    """Tracks cumulative distance (m) and speed (m/s) per stable player ID."""
    def __init__(self):
        self._data: Dict[int, Dict] = {}

    def update(self, sid: int, x_px: float, y_px: float, frame_idx: int, fps: float):
        d = self._data.get(sid)
        if d is None:
            d = {
                "last_x_px": x_px, "last_y_px": y_px, "last_frame": frame_idx,
                "cum_m": 0.0, "inst_mps": 0.0, "ema_mps": 0.0,
                "max_mps": 0.0, "trail": [], "active_time_s": 0.0  # list[(x_px,y_px,frame_idx)]
            }
            self._data[sid] = d
            d["trail"].append((x_px, y_px, frame_idx))
            return d

        dt_frames = max(1, frame_idx - d["last_frame"])
        dt_s = dt_frames / max(1e-6, fps)

        d["active_time_s"] += dt_s #For time computation

        dx_m = (x_px - d["last_x_px"]) * PIXEL_TO_METER
        dy_m = (y_px - d["last_y_px"]) * PIXEL_TO_METER
        step_m = math.hypot(dx_m, dy_m)
        inst_mps = step_m / dt_s

        ema = SPEED_EMA_ALPHA * inst_mps + (1.0 - SPEED_EMA_ALPHA) * d["ema_mps"]

        d["cum_m"] += step_m
        d["inst_mps"] = inst_mps
        d["ema_mps"] = ema
        d["max_mps"] = max(d["max_mps"], ema)
        d["last_x_px"], d["last_y_px"], d["last_frame"] = x_px, y_px, frame_idx

        d["trail"].append((x_px, y_px, frame_idx))
        if len(d["trail"]) > TRAIL_LEN_FRAMES:
            d["trail"] = d["trail"][-TRAIL_LEN_FRAMES:]

        return d

    def summary(self):
        out = {}

        # Step 1: Filter out players with active time < 3 sec
        filtered = {sid: d for sid, d in self._data.items() if d["active_time_s"] >= 3.0}

        if not filtered:
            return out  # no valid players


        # Step 2: collect raw metrics for all players
        distances = [d["cum_m"] for d in filtered.values()] # total distance
        avg_speeds = [d["ema_mps"] for d in filtered.values()] # average speed 
        max_speeds = [d["max_mps"] for d in filtered.values()] # max speed
        times = [d["active_time_s"] for d in filtered.values()] # total active time

  

        # Helper for min-max normalization
        def normalize(vals):
            min_v, max_v = min(vals), max(vals)
            if max_v == min_v:
                return [0.5]*len(vals)
            return [(v - min_v) / (max_v - min_v) for v in vals]

        dist_norm = normalize(distances)
        avg_norm = normalize(avg_speeds)
        max_norm = normalize(max_speeds)

        #Active time calculation
        max_time = max(times)
        time_norm = [t / max_time if max_time > 0 else 0 for t in times] 


        # Step 2: compute stamina
        stamina_scores = []
        for i, sid in enumerate(filtered.keys()):
            d = filtered[sid]
            base_score = 0.5*dist_norm[i] + 0.3*avg_norm[i] + 0.2*max_norm[i]
            score = base_score * time_norm[i] 
            out[sid] = {
                "total_distance_m": d["cum_m"], # total distance
                "avg_speed_mps": d["ema_mps"], # average speed
                "max_speed_mps": d["max_mps"], # maximum speed
                "total_active_time_s": d["active_time_s"], # total active timfe
                "stamina": round(score, 3), # final stamina score
                "stamina_percentage": round(score*100, 1) # stamina as percentage
            }
            stamina_scores.append(score)

        return out

def _make_players_tracker(fps: float):
    """
    Create a ByteTrack tracker tuned to keep IDs alive ~TRACK_KEEP_FRAMES frames.
    Works across supervision versions (with or without constructor args).
    """
    try:
        tracker = sv.ByteTrack(
            track_thresh=TRACK_THRESH,
            match_thresh=MATCH_THRESH,
            track_buffer=int(TRACK_KEEP_FRAMES),
            frame_rate=fps,
            mot20=False
        )
        return tracker
    except TypeError:
        tracker = sv.ByteTrack()  # newer supervision builds

        # Best-effort tuning via attributes if present
        for attr_path, value in [
            ("tracker_args.track_buffer", int(TRACK_KEEP_FRAMES)),
            ("tracker_args.match_thresh", float(MATCH_THRESH)),
            ("tracker_args.track_thresh", float(TRACK_THRESH)),
            ("frame_rate", float(fps)),
        ]:
            cur = tracker
            parts = attr_path.split(".")
            try:
                for p in parts[:-1]:
                    cur = getattr(cur, p)
                setattr(cur, parts[-1], value)
            except Exception:
                pass

        return tracker



# ===================== Helpers =====================

def _detections_from_serialized(xyxy, class_id=None, confidence=None, tracker_id=None):
    """Rebuild supervision.Detections from serialized data."""
    if xyxy is None or len(xyxy) == 0:
        return sv.Detections.empty()
    det = sv.Detections(
        xyxy=np.array(xyxy, dtype=np.float32),
        class_id=(None if class_id is None else np.array(class_id, dtype=int)),
        confidence=(None if confidence is None else np.array(confidence, dtype=np.float32))
    )
    if tracker_id is not None:
        det.tracker_id = np.array(tracker_id, dtype=int)
    return det

def _update_tracks(tracker, player_detections: Detections) -> Detections:
    try:
        return tracker.update_with_detections(player_detections)
    except TypeError:
        return tracker.update_with_detections(detections=player_detections)


import numpy as np
from collections import defaultdict

# --- helpers (reuse same possession logic you liked in goal attempts) ---
def _frame_possessor(projected_players, projected_ball, possession_threshold_cm=1200.0):
    if projected_ball is None or not projected_players:
        return None
    bx, by = projected_ball
    pts = np.array([p["pitch_xy"] for p in projected_players], dtype=np.float32)
    d   = np.linalg.norm(pts - np.array([bx, by], dtype=np.float32), axis=1)
    i   = int(np.argmin(d))
    return projected_players[i]["sid"] if d[i] < possession_threshold_cm else None

def _path_distance(points):
    """sum of segment lengths over a list of (x,y) points (None-safe)."""
    dist = 0.0
    last = None
    for p in points:
        if p is not None and last is not None:
            dist += float(np.hypot(p[0]-last[0], p[1]-last[1]))
        last = p if p is not None else last
    return dist

from collections import defaultdict

def detect_completed_passes(
    frames,          # list of dicts: {"projected_players": [...], "projected_ball": (x,y)|None, "timestamp": float}
    CONFIG=None,     # not required here, but kept for symmetry
    fps=None,
    params=None
):
    """
    Detects ALL ball possession changes (same-team and cross-team), and filters
    for realistic pass-like transitions based on distance, timing, and ball control.

    Returns:
      {
        "players": { sid: {"passes": int, "timestamps": [t,...]} },
        "pairs":   { "A->B": {"count": int, "timestamps":[...] } },
        "all_passes": [
            {
              "passer", "receiver",
              "team_from", "team_to",
              "same_team": bool,
              "t_start", "t_receive",
              "travel_cm",
              "frames": [i_start, i_receive]
            }, ...
        ],
        "diag": {...}
      }
    """

    # --- PARAMETERS ---
    P = {
        "possession_threshold": 800.0,   # cm (who owns the ball)
        "lookahead_s": 2.0,              # within this, receiver must control (completed)
        "min_travel_cm": 300.0,          # cm (~8 m) min ball travel (avoids tiny taps)
        "min_time_s": 0.10,              # at least 0.1 s in flight
        "dedup_cooldown_s": 0.30,        # avoid double-counting jittery changes
        "min_possession_s": 0.30,        # must hold ball this long before/after pass
    }
    if params:
        P.update(params)

    # --- BUILD FRAME SERIES ---
    T, BALL, PLAYERS, POSS = [], [], [], []
    for i, f in enumerate(frames):
        t = f.get("timestamp", (i if fps is None else i / float(fps)))
        T.append(float(t))
        BALL.append(f.get("projected_ball"))
        plist = f.get("projected_players", [])
        PLAYERS.append(plist)
        POSS.append(_frame_possessor(plist, BALL[-1], P["possession_threshold"]))

    # --- sid -> team map ---
    team_by_sid = {}
    for plist in PLAYERS:
        for p in plist:
            team_by_sid[p["sid"]] = p["team_id"]

    # --- containers ---
    per_player = defaultdict(lambda: {"passes": 0, "timestamps": []})
    per_pair   = defaultdict(lambda: {"count": 0, "timestamps": []})
    all_passes = []
    last_time_by_passer = defaultdict(lambda: -1e9)

    n_frames = len(frames)
    diag = {
        "frames": n_frames,
        "frames_with_ball": sum(1 for b in BALL if b is not None),
        "frames_with_possessor": sum(1 for s in POSS if s is not None),
        "candidate_changes": 0,
        "reject_short_travel": 0,
        "reject_short_time": 0,
        "reject_short_possession": 0,
        "accepted": 0
    }

    # --- helper to compute possession duration around a frame ---
    def duration_of_possession(idx, sid, direction=1):
        if sid is None:
            return 0.0
        start = idx
        while 0 <= start - direction < n_frames and POSS[start - direction] == sid:
            start -= direction
        end = idx
        while 0 <= end + direction < n_frames and POSS[end + direction] == sid:
            end += direction
        return abs(T[end] - T[start])

    # --- MAIN LOOP ---
    i = 0
    while i < n_frames - 1:
        s0 = POSS[i]
        s1 = POSS[i + 1]
        if s0 is None or s1 is None or s0 == s1:
            i += 1
            continue

        diag["candidate_changes"] += 1

        team0 = team_by_sid.get(s0, "Unknown")
        team1 = team_by_sid.get(s1, "Unknown")
        same_team = (team0 == team1) and (team0 != "Unknown")

        # --- find the contiguous region ---
        i_start = i
        while i_start - 1 >= 0 and POSS[i_start - 1] == s0:
            i_start -= 1
        i_recv = i + 1
        t_start = T[i_start]

        # bound lookahead for receiver
        max_t = T[i_start] + P["lookahead_s"]
        while i_recv < n_frames and T[i_recv] <= max_t and POSS[i_recv] != s1:
            i_recv += 1
        if i_recv >= n_frames or POSS[i_recv] != s1:
            i += 1
            continue

        t_recv = T[i_recv]
        if (t_recv - t_start) < P["min_time_s"]:
            diag["reject_short_time"] += 1
            i += 1
            continue

        # --- possession duration checks ---
        pre_dur = duration_of_possession(i_start, s0, direction=1)
        post_dur = duration_of_possession(i_recv, s1, direction=1)
        if pre_dur < P["min_possession_s"] or post_dur < P["min_possession_s"]:
            diag["reject_short_possession"] += 1
            i += 1
            continue

        # --- ball travel distance ---
        travel_cm = _path_distance(BALL[i_start:i_recv + 1])
        if travel_cm < P["min_travel_cm"]:
            diag["reject_short_travel"] += 1
            i += 1
            continue

        # --- dedup passes by same passer ---
        if (t_start - last_time_by_passer[s0]) < P["dedup_cooldown_s"]:
            i += 1
            continue

        # --- ACCEPT AND SAVE EVENT ---
        ev = {
            "passer": s0,
            "receiver": s1,
            "team_from": team0,
            "team_to": team1,
            "same_team": same_team,
            "t_start": t_start,
            "t_receive": t_recv,
            "travel_cm": float(travel_cm),
            "frames": [i_start, i_recv],
        }
        all_passes.append(ev)

        per_player[s0]["passes"] += 1
        per_player[s0]["timestamps"].append(t_start)

        key = f"{s0}->{s1}"
        per_pair[key]["count"] += 1
        per_pair[key]["timestamps"].append(t_start)

        last_time_by_passer[s0] = t_start
        diag["accepted"] += 1

        i = i_recv
        continue

    # --- RETURN RESULTS ---
    return {
        "players": dict(per_player),
        "pairs": dict(per_pair),
        "all_passes": all_passes,
        "diag": diag,
    }


import math
from collections import defaultdict, deque

def _dist(a, b):
    ax, ay = a; bx, by = b
    return float(np.hypot(ax - bx, ay - by))

def _angle_between(vec_a, vec_b):
    ax, ay = vec_a; bx, by = vec_b
    na = math.hypot(ax, ay) + 1e-9
    nb = math.hypot(bx, by) + 1e-9
    cosang = (ax*bx + ay*by) / (na*nb)
    cosang = max(-1.0, min(1.0, cosang))
    return math.degrees(math.acos(cosang))

def _point_in_rect(p, rect):
    x, y = p
    return rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]

def _seg_intersects_rect(p1, p2, rect):
    x_min, y_min, x_max, y_max = rect
    x1, y1 = p1; x2, y2 = p2
    if _point_in_rect(p1, rect) or _point_in_rect(p2, rect):
        return True
    if max(x1, x2) < x_min or min(x1, x2) > x_max or max(y1, y2) < y_min or min(y1, y2) > y_max:
        return False
    def _ccw(A,B,C): return (C[1]-A[1])*(B[0]-A[0]) > (B[1]-A[1])*(C[0]-A[0])
    def _seg_int(A,B,C,D): return _ccw(A,C,D) != _ccw(B,C,D) and _ccw(A,B,C) != _ccw(A,B,D)
    corners = [(x_min,y_min),(x_max,y_min),(x_max,y_max),(x_min,y_max)]
    edges = [(corners[i], corners[(i+1)%4]) for i in range(4)]
    for e1, e2 in edges:
        if _seg_int(p1, p2, e1, e2): return True
    return False

def _penalty_boxes_from_config(CONFIG):
    L, W = CONFIG.length, CONFIG.width
    pb_len, pb_w = CONFIG.penalty_box_length, CONFIG.penalty_box_width
    y_min = (W - pb_w) / 2.0; y_max = (W + pb_w) / 2.0
    left_box  = (0.0, y_min, float(pb_len), y_max)
    right_box = (float(L - pb_len), y_min, float(L), y_max)
    left_ctr  = (pb_len/2.0, W/2.0); right_ctr = (L - pb_len/2.0, W/2.0)
    return left_box, right_box, left_ctr, right_ctr

def _frame_possessor(projected_players, projected_ball, possession_threshold_cm=800.0):
    if projected_ball is None or not projected_players:
        return None
    bx, by = projected_ball
    pts = np.array([p["pitch_xy"] for p in projected_players], dtype=np.float32)
    d   = np.linalg.norm(pts - np.array([bx, by], dtype=np.float32), axis=1)
    i   = int(np.argmin(d))
    return projected_players[i]["sid"] if d[i] < possession_threshold_cm else None

import numpy as np
import math
from collections import defaultdict

def detect_shots(
    frames, CONFIG,
    team_goal_direction=None,    # e.g. {"A":"right","B":"left"}; if None, side auto-inferred
    fps=None,
    params=None
):
    # ------ thresholds (cm / s) ------
    P = {
        "vel_window": 3,                    # frames for velocity smoothing
        "min_launch_speed": 900.0,          # cm/s (≈9 m/s) — filters taps
        "min_travel_after_launch": 1500.0,  # cm (15 m) unless ball enters the box
        "angle_to_box_thresh": 30.0,        # deg (ball velocity vs vector to box center)
        "max_lateral_dev": 900.0,           # cm sideways tolerance along path
        "possession_threshold": 800.0,      # cm (who owns the ball)
        "handoff_grace_s": 0.2,             # quick teammate control => pass, not shot
        "dedup_cooldown_s": 1.0,            # per-shooter de-dup
        "count_if_enters_box": True,
        # NEW: player must have had the ball for at least this long BEFORE launch
        "min_possession_before_shot_s": 2.0 # <-- your requirement
    }
    if params:
        P.update(params)

    left_box, right_box, left_ctr, right_ctr = _penalty_boxes_from_config(CONFIG)

    # time series
    series_t, series_ball, series_poss, series_players = [], [], [], []
    for idx, f in enumerate(frames):
        t = f.get("timestamp", (idx if fps is None else idx/float(fps)))
        series_t.append(float(t))
        series_ball.append(f.get("projected_ball"))
        plist = f.get("projected_players", [])
        series_players.append(plist)
        series_poss.append(_frame_possessor(plist, f.get("projected_ball"), P["possession_threshold"]))

    # latest team per sid
    latest_team_by_sid = {}
    for plist in series_players:
        for p in plist:
            latest_team_by_sid[p["sid"]] = p["team_id"]

    def _target_side(team_id, ball_xy):
        if team_goal_direction and team_goal_direction.get(team_id) in ("left","right"):
            return team_goal_direction[team_id]
        if ball_xy is None:
            return "right"
        bx, _ = ball_xy
        return "right" if abs(CONFIG.length - bx) < abs(bx - 0.0) else "left"

    def _ball_vel(i):
        win = int(P["vel_window"])
        j0 = max(0, i - win)
        j1 = i
        if series_ball[j1] is None:
            return (0.0, 0.0), 0.0
        k = j1 - 1
        while k >= j0 and series_ball[k] is None:
            k -= 1
        if k < 0 or series_ball[k] is None:
            return (0.0, 0.0), 0.0
        dt = series_t[j1] - series_t[k]
        if dt <= 1e-6:
            return (0.0, 0.0), 0.0
        vx = (series_ball[j1][0] - series_ball[k][0]) / dt
        vy = (series_ball[j1][1] - series_ball[k][1]) / dt
        return (vx, vy), float(np.hypot(vx, vy))

    # NEW: how long the current possessor has continuously owned the ball up to frame i
    def _possession_duration_until(i, sid):
        """continuous duration (s) ending at i where POSS == sid and BALL exists."""
        if sid is None:
            return 0.0
        j = i
        # walk back while same possessor and the ball is detected
        while j >= 0 and series_poss[j] == sid and series_ball[j] is not None:
            j -= 1
        j += 1  # first index of continuous segment
        return series_t[i] - series_t[j] if 0 <= j <= i else 0.0

    player_shots = defaultdict(lambda: {"shots": 0, "timestamps": [], "details": []})
    all_shots = []
    last_shot_time = defaultdict(lambda: -1e9)

    for i in range(len(frames)):
        ball_xy = series_ball[i]
        t = series_t[i]
        poss = series_poss[i]
        if ball_xy is None or poss is None:
            continue

        # NEW: require ≥ min_possession_before_shot_s of continuous possession BEFORE launch
        if _possession_duration_until(i, poss) < P["min_possession_before_shot_s"]:
            continue

        team_id = latest_team_by_sid.get(poss, "Unknown")
        side = _target_side(team_id, ball_xy)
        rect = (left_box if side == "left" else right_box)
        ctr  = (left_ctr if side == "left" else right_ctr)

        (vx, vy), speed = _ball_vel(i)
        if speed < P["min_launch_speed"]:
            continue

        ang = _angle_between((vx, vy), (ctr[0] - ball_xy[0], ctr[1] - ball_xy[1]))
        if ang > P["angle_to_box_thresh"]:
            continue

        # teammate handoff cancels
        cancel = False
        j = i + 1
        while j < len(frames) and (series_t[j] - t) <= P["handoff_grace_s"]:
            if series_poss[j] is not None and series_poss[j] != poss:
                cancel = True
                break
            j += 1
        if cancel:
            continue

        # forward scan for travel, lateral deviation, and entry
        entered_box, traveled, max_lat = False, 0.0, 0.0
        last = ball_xy
        (vx, vy), speed_now = _ball_vel(i)
        vnorm = max(1e-9, np.hypot(vx, vy))
        diru = (vx / vnorm, vy / vnorm)

        j = i + 1
        while j < len(frames) and (series_t[j] - t) <= 2.0:
            pnext = series_ball[j]
            if pnext is None:
                break
            # travel
            traveled += _dist(last, pnext)
            # lateral deviation from initial ray
            rel = (pnext[0] - ball_xy[0], pnext[1] - ball_xy[1])
            proj = rel[0] * diru[0] + rel[1] * diru[1]
            closest = (ball_xy[0] + proj * diru[0], ball_xy[1] + proj * diru[1])
            max_lat = max(max_lat, _dist(pnext, closest))
            # penalty-box entry
            if _point_in_rect(pnext, rect) or _seg_intersects_rect(last, pnext, rect):
                entered_box = True
                break
            last = pnext
            j += 1

        if not entered_box and traveled < P["min_travel_after_launch"]:
            continue
        if max_lat > P["max_lateral_dev"]:
            continue
        if (t - last_shot_time[poss]) < P["dedup_cooldown_s"]:
            continue

        ev = {
            "sid": poss,
            "team_id": team_id,
            "timestamp": t,
            "start_xy": (float(ball_xy[0]), float(ball_xy[1])),
            "v0_cmps": float(speed),
            "angle_to_target_deg": float(ang),
            "entered_box": bool(entered_box),
            "traveled_cm": float(traveled),
            "max_lateral_dev_cm": float(max_lat),
            "target_side": side,
            "target_rect": rect,
            # helpful for debugging:
            "possession_before_s": float(_possession_duration_until(i, poss))
        }
        player_shots[poss]["shots"] += 1
        player_shots[poss]["timestamps"].append(t)
        player_shots[poss]["details"].append(ev)
        all_shots.append(ev)
        last_shot_time[poss] = t

    return {"players": dict(player_shots), "all_shots": all_shots}
def detect_goals(
    frames, CONFIG,
    team_goal_direction=None,    # e.g. {"A":"right","B":"left"}
    fps=None,
    params=None
):
    """
    Detects goal events using similar logic to detect_shots().
    A goal is marked when a valid shot trajectory enters the goal region.
    """

    # ---------- thresholds (cm/s, etc.) ----------
    P = {
        "vel_window": 3,                    # smoothing window (frames)
        "min_launch_speed": 0.10,          # cm/s (~9 m/s)
        "angle_to_goal_thresh": 25.0,       # deg (toward goal opening)
        "possession_threshold": 800.0,      # cm
        "handoff_grace_s": 0.2,             # teammate grace before cancel
        "min_possession_before_shot_s": 0.01,
        "dedup_cooldown_s": 2.0,            # avoid double-counting same goal
        "goal_window_s": 2.0                # time window after launch to detect goal
    }
    if params:
        P.update(params)


    GOAL_LEFT = np.array([
        CONFIG.vertices[9],   # top of left goal
        CONFIG.vertices[12],  # bottom of left goal
    ], dtype=np.float32)

    # GOAL_RIGHT = np.array([
    #     CONFIG.vertices[24]- 100,  # top of right goal
    #     CONFIG.vertices[29] - 100,  # bottom of right goal
    # ], dtype=np.float32)
    
    GOAL_RIGHT = np.array([
        CONFIG.vertices[18] + np.array([+1100, 0], dtype=np.float32),  # shift x by -100
        CONFIG.vertices[19] + np.array([+1100, 0], dtype=np.float32),
    ], dtype=np.float32)
    # time series
    series_t, series_ball, series_poss, series_players = [], [], [], []
    for idx, f in enumerate(frames):
        t = f.get("timestamp", (idx if fps is None else idx / float(fps)))
        series_t.append(float(t))
        series_ball.append(f.get("projected_ball"))
        plist = f.get("projected_players", [])
        series_players.append(plist)
        series_poss.append(_frame_possessor(plist, f.get("projected_ball"), P["possession_threshold"]))

    # latest team per sid
    latest_team_by_sid = {}
    for plist in series_players:
        for p in plist:
            latest_team_by_sid[p["sid"]] = p["team_id"]

    def _target_side(team_id, ball_xy):
        if team_goal_direction and team_goal_direction.get(team_id) in ("left", "right"):
            return team_goal_direction[team_id]
        if ball_xy is None:
            return "right"
        bx, _ = ball_xy
        return "right" if abs(CONFIG.length - bx) < abs(bx - 0.0) else "left"

    def _ball_vel(i):
        win = int(P["vel_window"])
        j0 = max(0, i - win)
        j1 = i
        if series_ball[j1] is None:
            return (0.0, 0.0), 0.0
        k = j1 - 1
        while k >= j0 and series_ball[k] is None:
            k -= 1
        if k < 0 or series_ball[k] is None:
            return (0.0, 0.0), 0.0
        dt = series_t[j1] - series_t[k]
        if dt <= 1e-6:
            return (0.0, 0.0), 0.0
        vx = (series_ball[j1][0] - series_ball[k][0]) / dt
        vy = (series_ball[j1][1] - series_ball[k][1]) / dt
        return (vx, vy), float(np.hypot(vx, vy))
    
    def _seg_intersects_segment(p1, p2, q1, q2):
        """Check if line segments (p1,p2) and (q1,q2) intersect."""
        def ccw(a, b, c):
            return (c[1]-a[1])*(b[0]-a[0]) > (b[1]-a[1])*(c[0]-a[0])
        return ccw(p1,q1,q2) != ccw(p2,q1,q2) and ccw(p1,p2,q1) != ccw(p1,p2,q2)


    def _possession_duration_until(i, sid):
        """continuous duration (s) ending at i where POSS == sid and BALL exists."""
        if sid is None:
            return 0.0
        j = i
        while j >= 0 and series_poss[j] == sid and series_ball[j] is not None:
            j -= 1
        j += 1
        return series_t[i] - series_t[j] if 0 <= j <= i else 0.0

    player_goals = defaultdict(lambda: {"goals": 0, "timestamps": [], "details": []})
    all_goals = []
    last_goal_time = defaultdict(lambda: -1e9)

    # ---------- main loop ----------
    for i in range(len(frames)):
        ball_xy = series_ball[i]
        t = series_t[i]
        poss = series_poss[i]
        if ball_xy is None or poss is None:
            continue

        # ensure possession before shot
        if _possession_duration_until(i, poss) < P["min_possession_before_shot_s"]:
            continue

        team_id = latest_team_by_sid.get(poss, "Unknown")
        side = _target_side(team_id, ball_xy)
        goal_pts = GOAL_RIGHT if side == "right" else GOAL_LEFT
        if team_goal_direction:
            attacking_dir = team_goal_direction.get(team_id)
            if attacking_dir and side != attacking_dir:
                continue  # skip own goals
        (vx, vy), speed = _ball_vel(i)
        if speed < P["min_launch_speed"]:
            continue

        # direction check
        gx, gy = np.mean(goal_pts, axis=0)
        ang = _angle_between((vx, vy), (gx - ball_xy[0], gy - ball_xy[1]))
        if ang > P["angle_to_goal_thresh"]:
            continue

        # teammate handoff cancels
        cancel = False
        j = i + 1
        while j < len(frames) and (series_t[j] - t) <= P["handoff_grace_s"]:
            if series_poss[j] is not None and series_poss[j] != poss:
                cancel = True
                break
            j += 1
        if cancel:
            continue

        # forward scan for goal crossing
        goal_scored = False
        j = i + 1
        while j < len(frames) and (series_t[j] - t) <= P["goal_window_s"]:
            pnext = series_ball[j]
            if pnext is None:
                break
            if side == "right":
                if _seg_intersects_segment(ball_xy, pnext, goal_pts[0], goal_pts[1]):
                    goal_scored = True
                    break
            else:  # left side
                if _seg_intersects_segment(ball_xy, pnext, goal_pts[0], goal_pts[1]):
                    goal_scored = True
                    break
            j += 1

        if not goal_scored:
            continue
        if (t - last_goal_time[poss]) < P["dedup_cooldown_s"]:
            continue

        ev = {
            "sid": poss,
            "team_id": team_id,
            "timestamp": t,
            "goal_side": side,
            "ball_start_xy": (float(ball_xy[0]), float(ball_xy[1])),
            "v0_cmps": float(speed),
            "angle_to_goal_deg": float(ang),
            "possession_before_s": float(_possession_duration_until(i, poss)),
        }
        player_goals[poss]["goals"] += 1
        player_goals[poss]["timestamps"].append(t)
        player_goals[poss]["details"].append(ev)
        all_goals.append(ev)
        last_goal_time[poss] = t

    return {"players": dict(player_goals), "all_goals": all_goals}

from utils.perspective_transformation import CONFIG

def process_video(input_path: str, output_path: str, inference_model, output_folder) -> None:
    """
    Two-pass pipeline:
      Pass 1: detect + track + persistent IDs + kinematics
      Assign teams once (in-place with assign_teams)
      Pass 2: render with draw_annotations.py and save JSON
    """
    frames_out_for_shots = [] 
    frames_out_for_passes = []
    cap = cv2.VideoCapture(input_path)
    if not cap.isOpened():
        print(f"[ERROR] Failed to open video: {input_path}")
        return

    width  = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps    = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    print(f"[INFO] Processing '{input_path}' - {frame_count} frames at {fps:.2f} FPS.")
    print(f"[INFO] Using PIXEL_TO_METER = {PIXEL_TO_METER} (m/px).")

    # --- Init trackers & managers ---
    kalman_filter = BallKalmanFilter()
    tracker = _make_players_tracker(fps=fps)
    pid_manager = PersistentIDManager(
        frame_w=width, frame_h=height,
        relink_window=REAPPEAR_WINDOW_FRAMES,
        max_dist_ratio=MAX_RELINK_DIST_RATIO,
        gate_std=MAHA_GATE_STD
    )
    kin = PlayerKinematics()

    # --- Storage ---
    all_frames_tracking = []  # list of per-frame players dicts
    ball_positions = {}       # frame_idx -> (x,y) or None
    frames_data = []          # serialized for rendering

    frame_idx = -1
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        frame_idx += 1

        # -------- Run inference --------
        detections: Detections = inference_model.infer(frame)

        # -------- Ball (class_id == 1) --------
        ball_mask = (detections.class_id == 1) if detections.class_id is not None else np.zeros((0,), dtype=bool)
        ball_detections = detections[ball_mask] if ball_mask is not None else sv.Detections.empty()
        use_kalman = False

        if len(ball_detections) > 0:
            idx = int(np.argmax(ball_detections.confidence)) if ball_detections.confidence is not None else 0
            ball_box = ball_detections.xyxy[idx]
            cx = float((ball_box[0] + ball_box[2]) / 2.0)
            cy = float((ball_box[1] + ball_box[3]) / 2.0)
            kalman_filter.update((cx, cy))
            ball_positions[frame_idx] = (cx, cy)

            ball_xyxy = [ball_box.tolist()]
            ball_cls  = [0]
            ball_conf = [float(ball_detections.confidence[idx]) if ball_detections.confidence is not None else 1.0]
        else:
            prediction, missed_frames = kalman_filter.update(detection_xy=None)
            if prediction is not None and missed_frames < KALMAN_MISSING_THRESHOLD:
                px, py = prediction
                w, h = 20.0, 20.0
                ball_xyxy = [[px - w/2, py - h/2, px + w/2, py + h/2]]
                ball_cls  = [0]
                ball_conf = [0.0]
                use_kalman = True
                ball_positions[frame_idx] = (float(px), float(py))
            else:
                ball_xyxy, ball_cls, ball_conf = [], [], []
                ball_positions[frame_idx] = None

        # -------- Players (class != 1) --------
        if detections.class_id is None:
            player_detections = detections
        else:
            # player_mask = detections.class_id != 1
            player_mask = detections.class_id == 0
            player_detections = detections[player_mask]

        # --- run ByteTrack (support both API versions) ---
        try:
            tracked_players = tracker.update_with_detections(player_detections)
        except TypeError:
            tracked_players = tracker.update_with_detections(detections=player_detections)

        # Ensure tracker_id always exists
        if not hasattr(tracked_players, "tracker_id") or tracked_players.tracker_id is None:
            tracked_players.tracker_id = np.arange(len(tracked_players))

        # --- run PersistentIDManager ---
        frame_players = pid_manager.update(tracked_players, frame_idx)

        # --- update kinematics ---
        for dct in frame_players:
            sid = dct["player_id"]
            cx_px, cy_px = dct["player_coordinates"]
            kin.update(sid, cx_px, cy_px, frame_idx, fps)

        all_frames_tracking.append(frame_players)

        # --- store serialized data for pass 2 ---
        frames_data.append({
            "ball": {
                "xyxy": ball_xyxy,
                "class_id": ball_cls,
                "confidence": ball_conf,
                "use_kalman": use_kalman
            },
            "players_det": {
                "xyxy": player_detections.xyxy.tolist() if len(player_detections) > 0 else [],
                "class_id": player_detections.class_id.tolist() if (
                    len(player_detections) > 0 and player_detections.class_id is not None
                ) else [],
                "confidence": player_detections.confidence.tolist() if (
                    len(player_detections) > 0 and player_detections.confidence is not None
                ) else []
            },
            "tracked": {
                "xyxy": tracked_players.xyxy.tolist() if len(tracked_players) > 0 else [],
                "tracker_id": tracked_players.tracker_id.tolist() if (
                    len(tracked_players) > 0 and tracked_players.tracker_id is not None
                ) else []
            }
        })


    cap.release()

    # --- Assign teams (updates all_frames_tracking in-place) ---
    all_frames_tracking = assign_teams(all_frames_tracking, ball_positions, fps, kickoff_time_s=3)

    # Build sid->team map from last known assignment
    sid_to_team_latest = {}
    for frame in all_frames_tracking:
        for d in frame:
            if d.get("team_id") is not None:
                sid_to_team_latest[d["player_id"]] = d["team_id"]


    
    # --- PASS 2: Render ---
    cap = cv2.VideoCapture(input_path)
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(output_path, fourcc, fps, (width, height))

    frame_idx = -1
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        frame_idx += 1
        fd = frames_data[frame_idx]

        ball_det = _detections_from_serialized(fd["ball"]["xyxy"], fd["ball"]["class_id"], fd["ball"]["confidence"])
        player_det = _detections_from_serialized(fd["players_det"]["xyxy"], fd["players_det"]["class_id"], fd["players_det"]["confidence"])
        tracked_det = _detections_from_serialized(fd["tracked"]["xyxy"], tracker_id=fd["tracked"]["tracker_id"])

        annotated = draw_ann(
            frame=frame,
            frame_players=all_frames_tracking[frame_idx],
            tracked_players=tracked_det,
            kin=kin,
            pid_manager=pid_manager,
            ball_detections=ball_det,
            player_detections=player_det,
            use_kalman=fd["ball"]["use_kalman"],
            draw_ids=DRAW_IDS,
            draw_trail=DRAW_TRAIL
        )
        out.write(annotated)

    cap.release()
    out.release()

    # --- Input & Output paths
    OUTPUT_VIDEO_PATH = output_folder+r"/output_with_pitch.mp4"

    # --- Open video
    cap = cv2.VideoCapture(input_path)
    # --- Get properties
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS)
    # --- Video writer
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    writer = cv2.VideoWriter(OUTPUT_VIDEO_PATH, fourcc, fps, (W * 2, H))
    player_heatmaps = defaultdict(list)
    ball_heatmap =[]
    possession_heatmaps = defaultdict(list)  

    frame_idx = -1
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        frame_idx += 1
        fd = frames_data[frame_idx]
        ball_det = _detections_from_serialized(fd["ball"]["xyxy"], fd["ball"]["class_id"], fd["ball"]["confidence"])
        player_det = _detections_from_serialized(fd["players_det"]["xyxy"], fd["players_det"]["class_id"], fd["players_det"]["confidence"])
        tracked_det = _detections_from_serialized(fd["tracked"]["xyxy"], tracker_id=fd["tracked"]["tracker_id"])
        # --- call your function
        result = pitch_transformation(
            frame=frame,
            detections=all_frames_tracking[frame_idx],
            ball=ball_det,
            W=W,
            H=H
        )
        frames_out_for_shots.append({
            "projected_players": result["projected_players"],   # list[{sid, team_id, pitch_xy}]
            "projected_ball": result["projected_ball"],         # (x,y) or None
            "timestamp": float(frame_idx) / float(fps)
        })

        frames_out_for_passes.append({
            "projected_players": result["projected_players"],   # list[{sid, team_id, pitch_xy}]
            "projected_ball": result["projected_ball"],         # (x,y) or None
            "timestamp": float(frame_idx) / float(fps)
        })

        writer.write(result["combined"])

        # Save projected data for heatmaps later
        for p in result["projected_players"]:
            player_heatmaps[p["sid"]].append(p["pitch_xy"])

        if result["projected_ball"] is not None:
            ball_heatmap.append(result["projected_ball"])
            
                # Save possession events
        # if "possession_events" in result:
        #     for ev in result["possession_events"]:
        #         possession_heatmaps[ev["sid"]].append(ev["pitch_xy"])
        if "possession_events" in result:
            for ev in result["possession_events"]:
                possession_heatmaps[ev["sid"]].append((ev["pitch_xy"], ev["team_id"]))



    
    # -------------------------
# Shot detection + outputs
# -------------------------
# Optional: if you know team attacking directions, pass {"A":"right","B":"left"}.
# If you don't, leave None; it auto-infers per frame.
    SHOT_PARAMS = {
        # tweak as needed; these defaults already filter taps/passes
        # "min_launch_speed": 900.0,
        # "min_travel_after_launch": 1500.0,
        # "angle_to_box_thresh": 30.0,
        # "max_lateral_dev": 900.0,
        # "handoff_grace_s": 0.2,
        # "dedup_cooldown_s": 1.0,
    }

    shot_stats = detect_shots(
        frames=frames_out_for_shots,
        CONFIG=CONFIG,
        team_goal_direction=None,  # or {"A":"right","B":"left"} if you know
        fps=fps,
        params=SHOT_PARAMS
    )

    # save JSON
    shots_json_path = os.path.join(output_folder, "shot_stats.json")
    with open(shots_json_path, "w") as f:
        json.dump(shot_stats, f, indent=2)
    print(f"[INFO] Shot stats saved to {shots_json_path}")

    # also merge a simple per-player summary into your results JSON:
    per_player_shots = {sid: {"shots": d["shots"], "timestamps": d["timestamps"]}
                        for sid, d in shot_stats["players"].items()}
    result["shots"] = per_player_shots

    goal_stats = detect_goals(
    frames=frames_out_for_shots,
    CONFIG=CONFIG,
    team_goal_direction=None,  # or {"A": "right", "B": "left"}
    fps=fps,
    params=None
)
    # ---- Save JSON ----
    goal_json_path = os.path.join(output_folder, "goal_stats.json")
    with open(goal_json_path, "w") as f:
        json.dump(goal_stats, f, indent=2)
    print(f"[INFO] Goal stats saved to {goal_json_path}")

    # ---- Merge simple per-player summary ----
    per_player_goals = {
        sid: {"goals": d["goals"], "timestamps": d["timestamps"]}
        for sid, d in goal_stats["players"].items()
    }
    result["goals"] = per_player_goals
    
    pass_stats = detect_completed_passes(
    frames=frames_out_for_passes,
    CONFIG=CONFIG,
    fps=fps,
    params={
        # tune if you need:
        # "possession_threshold": 1200.0,
        # "lookahead_s": 2.5,
        # "min_travel_cm": 800.0,
        # "min_time_s": 0.10,
    }
    )

    # save standalone JSON
    passes_json_path = os.path.join(output_folder, "passes_completed.json")
    with open(passes_json_path, "w") as f:
        json.dump(pass_stats, f, indent=2)
    print(f"[INFO] Completed passes saved to {passes_json_path}")
    

    blocking = compute_blocking_stats(pass_stats,sid_to_team_latest)
    blocking_json_path = os.path.join(output_folder, "blocking.json")

    with open(blocking_json_path, "w", encoding="utf-8") as f:
    # Sort by count descending, player ID ascending for readability
        sorted_blocks = dict(sorted(blocking.items(), key=lambda x: (-x[1], x[0])))
        json.dump(sorted_blocks, f, indent=2)

    # blocking_json_path = os.path.join(output_folder, "blocking.txt")
     
    # with open(blocking_json_path, "w", encoding="utf-8") as f:
    #     for pid, count in sorted(blocking.items(), key=lambda x: (-x[1], x[0])):
    #         f.write(f"{pid} : {count}\n")
            
    passing = compute_passing_stats(pass_stats, sid_to_team_latest)
    passing_txt_path = os.path.join(output_folder, "passes.txt")

    with open(passing_txt_path, "w", encoding="utf-8") as f:
        for pid, count in sorted(passing.items(), key=lambda x: (-x[1], x[0])):
            f.write(f"{pid} : {count}\n")

    # merge compact summary into your results JSON
    result.setdefault("passes", {})
    for sid, d in pass_stats["players"].items():
        result["passes"][sid] = {"count": d["passes"], "timestamps": d["timestamps"]}
    cap.release()
    writer.release()
    ball_overlay = overlay_heatmap_on_pitch( ball_heatmap, alpha=0.6, sigma=30)
    cv2.imwrite(output_folder+"/ball_heatmap.png", ball_overlay)

    player_possession_maps = create_possession_heatmaps(possession_heatmaps)

    # Example: save heatmap for each player
    for sid, heatmap_img in player_possession_maps.items():
        cv2.imwrite(output_folder+f"/possession_heatmap_player_{sid}.png", heatmap_img)
        
    player_team_map = {p["sid"]: p["team_id"] for p in result["projected_players"]}
    stats = calculate_possession_stats(possession_heatmaps, output_folder+"/possession_stats.json")

    # print("Possession stats saved:", stats)

    # Player heatmaps
    for sid, points in player_heatmaps.items():
        if not points:
            continue
        player_overlay = overlay_heatmap_on_pitch( points, alpha=0.6, sigma=30)
        cv2.imwrite(output_folder+f"/player_{sid}_heatmap.png", player_overlay)

    print(f":white_check_mark: Output saved to {OUTPUT_VIDEO_PATH}")

    # ---- Emit stats to backend right here (independent of JSON files) ----
    import os as _os
    api_base = _os.getenv("ABWAAB_API_BASE")
    api_key = _os.getenv("ABWAAB_API_KEY")
    match_id = _os.getenv("ABWAAB_MATCH_ID")

    try:
        emit_all_stats_to_backend(
            match_id=match_id,
            api_base=api_base,
            api_key=api_key,
            sid_to_team_latest=sid_to_team_latest,
            pass_stats=pass_stats,
            shot_stats=shot_stats,
            goal_stats=goal_stats,
            blocking_stats=blocking,
            possession_stats=stats,
        )
    except Exception as e:
        print(f"[WARN] Emitting stats to backend failed: {e}")

    # --- Save JSON summary ---
    # kin.summary() returns a dict keyed by player ID (sid) with
    # - total_distance_m
    # - avg_speed_mps
    # - max_speed_mps
    # - total_active_time_s
    # - stamina
    # - stamina_percentage
    kin_summ = kin.summary()
    teams = {"A": [], "B": [], "Unknown": []}
    for sid in kin_summ.keys():
        t = sid_to_team_latest.get(sid)
        if t == "A":
            teams["A"].append(sid)
        elif t == "B":
            teams["B"].append(sid)
        else:
            teams["Unknown"].append(sid)


    players = {}
    for sid, stats in kin_summ.items():
        players[sid] = {
            "team_id": sid_to_team_latest.get(sid),
            **stats
        }

    # compute_stamina(players)

    results = {
        "video": os.path.basename(input_path), # input video filename
        "fps": fps, # frames per second
        "pixel_to_meter": PIXEL_TO_METER, # conversion factor
        "teams": teams, # players grouped by team
        "players": players # per-player metrics
    }

    json_path = output_path.rsplit('.', 1)[0] + "_results.json"
    with open(json_path, "w") as f:
        json.dump(results, f, indent=2)

    print(f"[OK] Wrote annotated video: {output_path}")
    print(f"[OK] Wrote results JSON:   {json_path}")
