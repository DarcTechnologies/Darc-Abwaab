import os
import time
from typing import Dict, Any, Optional

try:
    import requests
except Exception:
    requests = None


def _fmt_hms(seconds: float) -> str:
    try:
        s = int(max(0, seconds))
        h = s // 3600
        m = (s % 3600) // 60
        sec = s % 60
        return f"{h:02d}:{m:02d}:{sec:02d}"
    except Exception:
        return "00:00:00"


def _post_json(api_base: str, path: str, api_key: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if requests is None:
        print(f"[WARN] 'requests' not available; skipping POST {path}")
        return None
    url = api_base.rstrip('/') + path
    headers = {
        "X-API-Key": f"{api_key}",
        "Content-Type": "application/json",
    }
    try:
        r = requests.post(url, json=payload, headers=headers, timeout=30)
        if r.status_code >= 200 and r.status_code < 300:
            print(f"[INFO] POST {path} ok: {r.status_code}")
            try:
                return r.json()
            except Exception:
                return {"status": r.status_code}
        else:
            print(f"[ERROR] POST {path} failed: {r.status_code} - {r.text}")
            return None
    except Exception as e:
        print(f"[ERROR] POST {path} exception: {e}")
        return None


def emit_all_stats_to_backend(
    match_id: str,
    api_base: str,
    api_key: str,
    sid_to_team_latest: Dict[int, str],
    pass_stats: Optional[Dict[str, Any]] = None,
    shot_stats: Optional[Dict[str, Any]] = None,
    goal_stats: Optional[Dict[str, Any]] = None,
    blocking_stats: Optional[Dict[int, int]] = None,
    possession_stats: Optional[Dict[str, Any]] = None,
):
    """
    Push per-player, per-team, and goal events to backend APIs.
    Call from processing right where stats are computed (no file reads).
    """

    if not (api_base and api_key and match_id):
        print("[WARN] Skipping DB ingestion: missing API_BASE/API_KEY/MATCH_ID")
        return

    # --------- Build per-player aggregate ---------
    players: Dict[int, Dict[str, Any]] = {}

    # passes
    try:
        if pass_stats and "players" in pass_stats:
            for sid_str, pdata in pass_stats.get("players", {}).items():
                sid = int(sid_str)
                d = players.setdefault(sid, {})
                d["passes"] = int(pdata.get("passes", 0))
    except Exception as e:
        print(f"[WARN] pass_stats aggregation failed: {e}")

    # shots
    try:
        if shot_stats and "players" in shot_stats:
            for sid_str, pdata in shot_stats.get("players", {}).items():
                sid = int(sid_str)
                d = players.setdefault(sid, {})
                d["shooting"] = int(pdata.get("shots", 0))
    except Exception as e:
        print(f"[WARN] shot_stats aggregation failed: {e}")

    # goals (SUPPRESSED: Client requested not to store goals for now)
    try:
        if goal_stats and "players" in goal_stats:
            for sid_str, pdata in goal_stats.get("players", {}).items():
                sid = int(sid_str)
                d = players.setdefault(sid, {})
                d["goal_count"] = 0  # Send 0 instead of model detection
    except Exception as e:
        print(f"[WARN] goal_stats aggregation failed: {e}")

    # blocking
    try:
        if blocking_stats:
            for sid, count in blocking_stats.items():
                d = players.setdefault(int(sid), {})
                d["blocking"] = int(count)
    except Exception as e:
        print(f"[WARN] blocking_stats aggregation failed: {e}")

    # possession per player
    try:
        if possession_stats and "players" in possession_stats:
            for sid_str, pdata in possession_stats.get("players", {}).items():
                sid = int(sid_str)
                d = players.setdefault(sid, {})
                # Map JSON key to API expected field name
                val = pdata.get("possession_pct")
                if val is not None:
                    d["possession_percent"] = float(val)
    except Exception as e:
        print(f"[WARN] possession player aggregation failed: {e}")

    # Build payload for player-model-stats
    player_rows = []
    for sid, metrics in players.items():
        team = sid_to_team_latest.get(sid)
        if not team:
            # default to 'A' to avoid rejection; better to skip than send wrong team
            continue
        row = {
            "m_team_id": str(team),
            "m_player_id": int(sid),
        }
        # include only present metrics
        for k in ("shooting", "blocking", "goal_count", "possession_percent", "passes"):
            if k in metrics:
                row[k] = metrics[k]
        player_rows.append(row)

    if player_rows:
        _post_json(api_base, "/ingest/player-model-stats", api_key, {
            "match_id": str(match_id),
            "players": player_rows,
        })

    # --------- Build per-team aggregate ---------
    team_rows: Dict[str, Dict[str, Any]] = {}
    def _add_team_metric(team: str, key: str, val: int):
        if not team:
            return
        d = team_rows.setdefault(team, {})
        d[key] = int(d.get(key, 0)) + int(val)

    # aggregate from players for shots/goals/passes/blocks
    for sid, metrics in players.items():
        team = sid_to_team_latest.get(sid)
        if not team:
            continue
        if "passes" in metrics:
            _add_team_metric(team, "passes", metrics["passes"])
        if "shooting" in metrics:
            _add_team_metric(team, "shots", metrics["shooting"])
        if "goal_count" in metrics:
            _add_team_metric(team, "goals", metrics["goal_count"])
        if "blocking" in metrics:
            _add_team_metric(team, "blocks", metrics["blocking"])

    # possession per team from possession_stats
    try:
        if possession_stats and "teams" in possession_stats:
            for team_id, tdata in possession_stats.get("teams", {}).items():
                pct = tdata.get("possession_pct")
                if pct is not None:
                    d = team_rows.setdefault(str(team_id), {})
                    d["possession_percentage"] = float(pct)
    except Exception as e:
        print(f"[WARN] possession team aggregation failed: {e}")

    team_payload_rows = []
    for team_id, metrics in team_rows.items():
        row = {"m_team_id": str(team_id)}
        for k in ("goals", "blocks", "shots", "passes", "possession_percentage"):
            if k in metrics:
                row[k] = metrics[k]
        team_payload_rows.append(row)

    if team_payload_rows:
        _post_json(api_base, "/ingest/team-model-stats", api_key, {
            "match_id": str(match_id),
            "teams": team_payload_rows,
        })

    # --------- Goal events ---------
    try:
        if goal_stats and "all_goals" in goal_stats:
            events = []
            for ev in goal_stats.get("all_goals", []):
                team_id = ev.get("team_id")
                sid = int(ev.get("sid")) if ev.get("sid") is not None else None
                ts_sec = float(ev.get("timestamp", 0.0))
                if team_id and sid is not None:
                    events.append({
                        "team_id": str(team_id),
                        "sid": f"P{sid:03d}",
                        "timestamp": _fmt_hms(ts_sec),
                    })
            if events:
                # SUPPRESSED: Client requested not to store goals for now
                # _post_json(api_base, "/ingest/match-goals", api_key, {
                #     "match_id": str(match_id),
                #     "goals": events,
                # })
                pass
    except Exception as e:
        print(f"[WARN] goal events emit failed: {e}")

    # --------- Granular Events (Passes & Shots) ---------
    try:
        granular_events = []

        # 1. Process Passes
        if pass_stats and "all_passes" in pass_stats:
            for p in pass_stats.get("all_passes", []):
                granular_events.append({
                    "event_type": "pass",
                    "m_player_id": int(p["passer"]),
                    "m_team_id": str(p["team_from"]),
                    "clock_hms": _fmt_hms(p["t_start"]),
                    "details": {
                        "receiver_id": p.get("receiver"),
                        "team_to": p.get("team_to"),
                        "travel_cm": p.get("travel_cm"),
                        "t_receive": p.get("t_receive")
                    }
                })

        # 2. Process Shots
        if shot_stats and "all_shots" in shot_stats:
            for s in shot_stats.get("all_shots", []):
                granular_events.append({
                    "event_type": "shot",
                    "m_player_id": int(s["sid"]),
                    "m_team_id": str(s["team_id"]),
                    "clock_hms": _fmt_hms(s["timestamp"]),
                    "details": {
                        "v0_cmps": s.get("v0_cmps"),
                        "angle_deg": s.get("angle_to_target_deg"),
                        "entered_box": s.get("entered_box"),
                        "traveled_cm": s.get("traveled_cm")
                    }
                })

        if granular_events:
            _post_json(api_base, "/ingest/events", api_key, {
                "match_id": str(match_id),
                "events": granular_events
            })

    except Exception as e:
        print(f"[WARN] granular events emit failed: {e}")
