import requests
import json
import uuid

# Configuration
API_BASE = "http://127.0.0.1:8001"  # Update if your backend runs on a different port
API_KEY = "CHANGE_ME_BACKEND_API_KEY"   # Update with your actual API key
MATCH_ID = "883782ab-e98a-4f6c-ad0a-8ea05886d8f9" # Using id from test_endpoints.sh

HEADERS = {
    "X-API-Key": API_KEY,
    "Content-Type": "application/json"
}

def test_player_stats_suppression():
    print("\n--- Testing Player Model Stats Suppression ---")
    url = f"{API_BASE}/ingest/player-model-stats"
    payload = {
        "match_id": MATCH_ID,
        "players": [
            {
                "m_team_id": "A",
                "m_player_id": 7,
                "shooting": 2,
                "goal_count": 5,  # We are sending 5 goals
                "passes": 10
            }
        ]
    }
    response = requests.post(url, json=payload, headers=HEADERS)
    print(f"Status: {response.status_code}")
    print(f"Response: {response.json()}")
    print("Verification: Check DB. 'goal_count' for m_player_id 7 should be NULL despite sending 5.")

def test_team_stats_suppression():
    print("\n--- Testing Team Model Stats Suppression ---")
    url = f"{API_BASE}/ingest/team-model-stats"
    payload = {
        "match_id": MATCH_ID,
        "teams": [
            {
                "m_team_id": "A",
                "goals": 3,  # We are sending 3 goals
                "shots": 8,
                "passes": 45
            }
        ]
    }
    response = requests.post(url, json=payload, headers=HEADERS)
    print(f"Status: {response.status_code}")
    print(f"Response: {response.json()}")
    print("Verification: Check DB. 'goals' for m_team_id 'A' should be NULL despite sending 3.")

def test_match_goals_short_circuit():
    print("\n--- Testing Match Goals Event Suppression (Short Circuit) ---")
    url = f"{API_BASE}/ingest/match-goals"
    payload = {
        "match_id": MATCH_ID,
        "goals": [
            {"sid": "P007", "team_id": "T01", "timestamp": "00:10:15"},
            {"sid": "P008", "team_id": "T01", "timestamp": "00:25:30"}
        ]
    }
    response = requests.post(url, json=payload, headers=HEADERS)
    print(f"Status: {response.status_code}")
    print(f"Response: {response.json()}")
    print("Verification: Response should show 'inserted': 0 and contain the suppression note.")

if __name__ == "__main__":
    try:
        test_player_stats_suppression()
        test_team_stats_suppression()
        test_match_goals_short_circuit()
    except Exception as e:
        print(f"Error connecting to backend: {e}")
        print("Make sure your backend server is running at", API_BASE)
