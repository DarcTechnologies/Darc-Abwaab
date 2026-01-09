#!/bin/bash

#Match create with id 883782ab-e98a-4f6c-ad0a-8ea05886d8f9
export PGPASSWORD='61c0e4bF!@WQ!' && psql -h aws-1-eu-west-2.pooler.supabase.com -p 5432 -U postgres.ivjvvjgzistdfltyfsxd -d postgres -c "INSERT INTO matches (id, academy_id, home_team_id, away_team_id, status) VALUES ('883782ab-e98a-4f6c-ad0a-8ea05886d8f9', '00000000-0000-0000-0000-000000000001', '00000000-0000-0000-0000-000000000011', '00000000-0000-0000-0000-000000000012', 'processing') ON CONFLICT (id) DO NOTHING;" 2>&1

# Simple endpoint testing script
# No variables - just plain curl commands

echo "=== Testing Health Endpoint ==="
curl -s http://127.0.0.1:8001/health | jq .
echo -e "\n"

echo "=== Testing Database Health ==="
curl -s http://127.0.0.1:8001/health/db | jq .
echo -e "\n"

echo "=== Testing Process Start (Main Endpoint) ==="
echo "Note: Using a valid UUIDv4 for match_id. Generate new one with: uuidgen or python -c 'import uuid; print(uuid.uuid4())'"
echo "Replace the video path with your actual video file"
curl -X POST http://127.0.0.1:8001/process/start \
  -H "X-API-Key: CHANGE_ME_BACKEND_API_KEY" \
  -F "match_id=883782ab-e98a-4f6c-ad0a-8ea05886d8f9" \
  -F "device=cuda" \
  -F "file=@/home/taahaiqbal27/MTIS/abwab/Abwaab/input_videos/uploaded_0b506c56451d4acbbe9467a207b543a3.mp4" | jq .
echo -e "\n"

echo "=== Testing Process Status ==="
echo "Note: Replace YOUR_JOB_ID_HERE with actual job_id from process/start response above"
curl -s http://127.0.0.1:8001/process/status/YOUR_JOB_ID_HERE \
  -H "X-API-Key: CHANGE_ME_BACKEND_API_KEY" | jq .
echo -e "\n"

echo "=== Testing Get Player Model Stats ==="
echo "Note: This endpoint requires player mappings (m_player_id -> c_player_id)"
echo "For testing raw stats without mappings, query database directly or check /ingest endpoints"
echo "Example with mapping:"
curl -s "http://127.0.0.1:8001/get/player-model-stats?match_id=883782ab-e98a-4f6c-ad0a-8ea05886d8f9&m_player_id=7" \
  -H "X-API-Key: CHANGE_ME_BACKEND_API_KEY" | jq .
echo -e "\n"

echo "=== Direct Database Query (Raw Stats) ==="
echo "To see raw ingested stats without mappings:"
echo 'psql $DATABASE_URL -c "SELECT * FROM player_model_stats WHERE match_id = '\''883782ab-e98a-4f6c-ad0a-8ea05886d8f9'\'';"'
echo -e "\n"

echo "=== Testing Get Team Model Stats ==="
echo "Note: This endpoint also requires team mappings (m_team_id -> c_team_id)"
curl -s "http://127.0.0.1:8001/get/team-model-stats?match_id=883782ab-e98a-4f6c-ad0a-8ea05886d8f9&m_team_id=B" \
  -H "X-API-Key: CHANGE_ME_BACKEND_API_KEY" | jq .
echo -e "\n"

echo "=== Testing Get Match Goals ==="
curl -s "http://127.0.0.1:8001/get/match-goals/883782ab-e98a-4f6c-ad0a-8ea05886d8f9" \
  -H "X-API-Key: CHANGE_ME_BACKEND_API_KEY" | jq .
echo -e "\n"

echo "All tests completed!"
