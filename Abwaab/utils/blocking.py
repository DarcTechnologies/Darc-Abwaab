from collections import defaultdict
import json

def compute_blocking_stats(pass_stats, sid_to_team_latest):
    """
    Compute blocking stats using the 'pairs' section of pass_stats.

    A block is counted if the pass pair (passer -> receiver)
    is between players on different teams. The receiver gets credit
    for the block.

    Args:
        pass_stats: dict containing "pairs" with entries like "15->3": {"count": 1, ...}
        sid_to_team_latest: dict mapping player_id -> team_id
        outfile: output text file path
    """
    blocks = defaultdict(int)

    outfile = 'block.txt'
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

        # Count a block if teams differ
        if passer_team != receiver_team:
            blocks[receiver] += val.get("count", 0)
    # with open(outfile, "w", encoding="utf-8") as f:
    #         for pid, count in sorted(blocks.items(), key=lambda x: (-x[1], x[0])):
    #             f.write(f"{pid} : {count}\n")

    return dict(blocks)


# with open("output_videos/passes_completed.json", "r", encoding="utf-8") as f:
#         pass_stats = json.load(f)

#     # Your provided mapping
# sid_to_team_latest = {
#         1: 'A', 2: 'B', 3: 'B', 4: 'A', 5: 'B', 6: 'B', 7: 'A', 8: 'A',
#         9: 'B', 10: 'A', 11: 'A', 12: 'B', 13: 'B', 14: 'B', 15: 'B',
#         16: 'A', 17: 'A', 18: 'A', 19: 'B', 20: 'A', 21: 'B', 22: 'B',
#         23: 'A', 24: 'A', 25: 'B', 26: 'A', 27: 'A', 28: 'A'
#     }

# blocking_stats = compute_blocking_stats(pass_stats, sid_to_team_latest)
# print("Blocking stats saved to blocking.txt:")
# print(blocking_stats)