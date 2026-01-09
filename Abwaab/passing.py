from __future__ import annotations
from typing import Dict, List, Tuple, Optional
import json
import math
from collections import defaultdict


FramePlayers = List[Dict]
AllFramesTracking = List[FramePlayers]
BallPositions = Dict[int, Optional[Tuple[float, float]]]


def _extract_team_map(all_frames_tracking: AllFramesTracking) -> Dict[int, Optional[str]]:
    team_map: Dict[int, Optional[str]] = {}
    for frame in all_frames_tracking:
        for p in frame:
            pid = int(p["player_id"])
            tid = p.get("team_id")
            if pid not in team_map and tid is not None:
                team_map[pid] = tid
    return team_map


def _nearest_player_to_ball(players: FramePlayers, ball_xy: Tuple[float, float]) -> Optional[Tuple[int, float, Tuple[float,float], Optional[str]]]:
    if not players:
        return None
    bx, by = ball_xy
    best = None
    best_d = float("inf")
    for p in players:
        cx, cy = p["player_coordinates"]
        d = math.hypot(cx - bx, cy - by)
        if d < best_d:
            best_d = d
            best = (int(p["player_id"]), best_d, (float(cx), float(cy)), p.get("team_id"))
    return best


def compute_passes(
    all_frames_tracking: AllFramesTracking,
    ball_positions: BallPositions,
    fps: float,
    radius_px: float = 60.0,
    min_gap_frames: int = 3,
    max_gap_frames: int = 30,
    min_ball_travel_px: float = 25.0,
) -> List[Dict]:
    team_map = _extract_team_map(all_frames_tracking)
    possessors: Dict[int, Optional[int]] = {}
    possessor_xy: Dict[int, Optional[Tuple[float, float]]] = {}

    for f_idx, players in enumerate(all_frames_tracking):
        ball_xy = ball_positions.get(f_idx)
        if ball_xy is None:
            possessors[f_idx] = None
            possessor_xy[f_idx] = None
            continue
        nearest = _nearest_player_to_ball(players, ball_xy)
        if nearest is None:
            possessors[f_idx] = None
            possessor_xy[f_idx] = None
            continue
        pid, dist_px, pxy, _tid = nearest
        if dist_px <= radius_px:
            possessors[f_idx] = pid
            possessor_xy[f_idx] = pxy
        else:
            possessors[f_idx] = None
            possessor_xy[f_idx] = None

    pass_events: List[Dict] = []
    last_control_frame: Dict[int, int] = {}
    last_ball_xy_when_control: Dict[int, Tuple[float, float]] = {}

    last_pid: Optional[int] = None
    for f_idx in range(len(all_frames_tracking)):
        pid = possessors.get(f_idx)
        if pid is not None:
            last_control_frame[pid] = f_idx
            if ball_positions.get(f_idx) is not None:
                last_ball_xy_when_control[pid] = ball_positions[f_idx]

        if pid is not None and last_pid is not None and pid != last_pid:
            A = last_pid
            B = pid
            if A in last_control_frame:
                f_from = last_control_frame[A]
                f_to = f_idx
                gap = f_to - f_from
                if min_gap_frames <= gap <= max_gap_frames:
                    bx1 = last_ball_xy_when_control.get(A, None)
                    bx2 = ball_positions.get(f_to, None)
                    travel = 0.0
                    if bx1 is not None and bx2 is not None:
                        travel = math.hypot(bx2[0] - bx1[0], bx2[1] - bx1[1])
                    if travel >= min_ball_travel_px:
                        team_A = team_map.get(A)
                        team_B = team_map.get(B)
                        if team_A is not None and team_B is not None and team_A == team_B:
                            pass_events.append({
                                "from_id": A,
                                "to_id": B,
                                "team": team_A,
                                "frame_from": f_from,
                                "frame_to": f_to,
                            })
        last_pid = pid

    return pass_events


def save_per_player_passes(pass_events: List[Dict], out_txt_path: str) -> None:
    passes_by_player = defaultdict(int)
    for p in pass_events:
        passes_by_player[p["from_id"]] += 1
    total = len(pass_events)
    lines = [f"Player {pid} - Passes: {count}" for pid, count in sorted(passes_by_player.items())]
    lines.append(f"\nTotal passes: {total}")
    with open(out_txt_path, "w") as f:
        f.write("\n".join(lines))
    print(f"[INFO] Saved per-player pass totals to {out_txt_path}")
