from collections import defaultdict
import json
import os

def compute_passing_stats(pass_stats, sid_to_team_latest):
    """
    Compute passing stats using the 'pairs' section of pass_stats.

    A pass is counted if the pair (passer -> receiver)
    is between players on the same team. The passer gets credit
    for the pass.

    Args:
        pass_stats: dict containing "pairs" with entries like "15->3": {"count": 1, ...}
        sid_to_team_latest: dict mapping player_id -> team_id
    """
    passes = defaultdict(int)

    pairs = pass_stats.get("pairs", {})
    for key, val in pairs.items():
        # key format: "passer->receiver"
        try:
            passer_str, receiver_str = key.split("->")
            passer = int(passer_str)
            receiver = int(receiver_str)
        except ValueError:
            continue

        passer_team = sid_to_team_latest.get(passer)
        receiver_team = sid_to_team_latest.get(receiver)

        # Skip if either team unknown
        if passer_team is None or receiver_team is None:
            continue

        # Count a pass if teams are the same
        if passer_team == receiver_team:
            passes[passer] += val.get("count", 0)

    return dict(passes)