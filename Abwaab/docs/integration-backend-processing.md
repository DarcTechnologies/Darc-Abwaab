# Abwaab Processing ↔ Backend Integration Guide

This document specifies exactly where backend APIs are used within the processing pipeline, what payloads they expect, and how outputs produced by `Abwaab` map to those APIs. It also defines the trigger endpoint to start processing and push stats immediately when files are created.

## Overview
- Processing lives in `Abwaab/` and generates JSON outputs under `Abwaab/output_videos/`.
- Backend APIs live in `Abwab-BE/` and provide ingestion endpoints to push stats into the DB.
- Integration occurs right after each JSON file is written: processing posts per-player, per-team, and event data to backend.

## Processing Entry Points
- `Abwaab/main.py`
  - Current: iterates `input_videos/` and calls `process_video(...)`.
  - Refactor: expose `run_single(...)` and `run_batch(...)` to allow backend/CLI to start processing for a given file, then call emitters that POST to backend.
- `Abwaab/video_utils.py`
  - Produces these files (names may vary per run):
    - `passes_completed.json`
    - `possession_stats.json`
    - `shot_stats.json`
    - `goal_stats.json`
    - `blocking.json`

## Backend APIs Used

### 1) Player Model Stats
- Endpoint: `POST /ingest/player-model-stats`
- Router: `Abwab-BE/app/routers/player_model_stats.py`
- Use this for per-player metrics.
- Payload shape:
```json
{
  "match_id": "<UUID>",
  "players": [
    {
      "m_team_id": "A|B",
      "m_player_id": 12,
      "shooting": 3,
      "blocking": 1,
      "goal_count": 1,
      "possession_percent": 42.5,
      "passes": 7
    }
  ]
}
```
- Upsert: default `upsert=true` so repeated calls update existing rows.

### 2) Team Model Stats
- Endpoint: `POST /ingest/team-model-stats`
- Router: `Abwab-BE/app/routers/team_model_stats.py`
- Use this for per-team aggregates.
- Payload shape:
```json
{
  "match_id": "<UUID>",
  "teams": [
    {
      "m_team_id": "A",
      "goals": 2,
      "blocks": 5,
      "shots": 9,
      "passes": 220,
      "possession_percentage": 51.2
    },
    {
      "m_team_id": "B",
      "goals": 1,
      "blocks": 3,
      "shots": 7,
      "passes": 198,
      "possession_percentage": 48.8
    }
  ]
}
```
- Upsert: default `upsert=true` so repeated calls update existing rows.

### 3) Match Goals (Events)
- Endpoint: `POST /ingest/match-goals`
- Router: `Abwab-BE/app/routers/ingest_match_goals.py`
- Use this for discrete goal events.
- Payload shape:
```json
{
  "match_id": "<UUID>",
  "goals": [
    { "team_id": "A", "sid": "P005", "timestamp": "00:12:34" },
    { "team_id": "B", "sid": "P011", "timestamp": "00:47:03" }
  ]
}
```
- Notes:
  - `sid` is parsed server-side to `m_player_id` (e.g., "P005" → 5).
  - `timestamp` must be `HH:MM:SS`.

### Read APIs (for consumers/UI)
- Player aggregated: `GET /player/stats?match_id=<UUID>&player_id=<UUID>`
- Team aggregated: `GET /team/stats?match_id=<UUID>&team_id=<UUID>`

## Mapping Processing Outputs → API Calls

After `process_video(...)` finishes writing each file, call the corresponding API with transformed data:

- `output_videos/passes_completed.json`
  - Per-player: map to `players[].passes` → `POST /ingest/player-model-stats`.
  - Per-team: aggregate `passes` per team → `POST /ingest/team-model-stats`.

- `output_videos/possession_stats.json`
  - Per-team: `possession_percentage` → `POST /ingest/team-model-stats`.
  - Per-player (if available): `possession_percent` → `POST /ingest/player-model-stats`.

- `output_videos/shot_stats.json`
  - Per-player: `shooting`, `goal_count` → `POST /ingest/player-model-stats`.
  - Per-team: `shots`, `goals` → `POST /ingest/team-model-stats`.

- `output_videos/blocking.json`
  - Per-player: `blocking` → `POST /ingest/player-model-stats`.
  - Per-team: `blocks` → `POST /ingest/team-model-stats`.

- `output_videos/goal_stats.json`
  - Events: `{team_id, sid, timestamp}` → `POST /ingest/match-goals`.
  - If only team totals are present, also contribute `goals` to `team-model-stats`.

## Trigger: Start Processing + Push to DB

You have two options; pick one or use both:

### A) Backend-triggered processing (recommended for unified control)
- New router: `Abwab-BE/app/routers/process.py`
- `POST /process/start`
  - Accepts `multipart/form-data` (video upload) or JSON with `video_path`.
  - Required: `match_id` (UUID). Optional: `model_path`, calibration points `P0..P6`, `device`.
  - Action: saves the video to `Abwaab/input_videos/`, launches `run_single(...)` in background.
  - `run_single(...)` will call emitters to push stats to the DB when each JSON is written.
- `GET /process/status/{job_id}`
  - Poll for status, includes output file paths in `Abwaab/output_videos/`.

### B) Processing-triggered push (no new backend route)
- Modify `Abwaab/main.py` to call emitters after each file processing, posting directly to backend using `API_BASE` + `API_KEY` env vars.
- Trigger: file-drop or cron into `Abwaab/input_videos/` starts processing; stats are posted as soon as they are produced.

## Automatic Ingestion (Implemented)
- Implemented in `Abwaab/utils/emit_stats.py` and wired in `Abwaab/video_utils.py`.
- Processing now pushes stats to the backend right when they are created (no JSON reads).
- Configuration via environment variables:
  - `ABWAAB_API_BASE` (e.g., `http://localhost:8000`)
  - `ABWAAB_API_KEY` (Bearer token for `require_auth()`)
  - `ABWAAB_MATCH_ID` (UUID of the match)
- Install dependency:
```bash
pip install -r Abwaab/requirements.txt
```
- Run processing (existing workflow):
```bash
python Abwaab/main.py
```
- As videos are processed, the code emits:
  - `POST /ingest/player-model-stats` with per-player metrics
  - `POST /ingest/team-model-stats` with team aggregates
  - `POST /ingest/match-goals` with goal events

## Implementation Locations

- Emitters module: `Abwaab/utils/emit_stats.py`
  - `emit_player_stats(match_id, api_base, api_key, outputs_dir)`
  - `emit_team_stats(match_id, api_base, api_key, outputs_dir)`
  - `emit_match_goals(match_id, api_base, api_key, outputs_dir)`
  - Each reads the relevant JSON(s), builds payloads, POSTS to backend, logs results.

- Processing entry: `Abwaab/main.py`
  - Add `run_single(...)` and `run_batch(...)`.
  - After `process_video(...)`, call emitters with the given `match_id`.

- Optional backend router: `Abwab-BE/app/routers/process.py`
  - Implements `POST /process/start` and `GET /process/status/{job_id}` using `BackgroundTasks`.

## Authentication and Config
- Use the existing `require_auth()` in backend; send `Authorization: Bearer <API_KEY>` header.
- Config values:
  - `API_BASE`: e.g., `http://localhost:8000` or production URL
  - `API_KEY`: matches backend config

## Example Call Sequence (Backend-triggered)
1. Client uploads video and starts processing:
```http
POST /process/start
Authorization: Bearer <API_KEY>
Content-Type: multipart/form-data

match_id=<UUID>
file=@kickoff_1_0.mp4
model_path=models/best_2025_12_08.pt
```
2. Backend saves video and launches processing.
3. `process_video(...)` writes `*.json` files.
4. Emitters POST to:
   - `/ingest/player-model-stats`
   - `/ingest/team-model-stats`
   - `/ingest/match-goals`
5. Client polls:
```http
GET /process/status/<job_id>
Authorization: Bearer <API_KEY>
```
6. Client consumes read endpoints:
   - `GET /player/stats?match_id=<UUID>&player_id=<UUID>`
   - `GET /team/stats?match_id=<UUID>&team_id=<UUID>`

## Error Handling
- Emitters should continue processing even if an API call fails; log errors and optionally retry.
- Backoff and deduplication are handled by `upsert=true` for model stats.
- `match-goals` rejects duplicates per `(match_id, m_team_id, m_player_id, clock_hms)`; send only new events or accept partial success in response.

## Notes on IDs
- `m_team_id` must be `A`, `B` (or `C` if used).
- `m_player_id` is the model’s player number (int). If you only have `sid` strings like `P005`, parse to `5` client-side or rely on the goals API to parse server-side.

---
This mapping is designed to be immediately actionable: add the emitters and hook them after `process_video(...)` writes JSONs, or expose the backend trigger to start the whole pipeline and let the processing push its stats into the DB automatically.
