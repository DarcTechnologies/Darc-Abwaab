# Abwaab-BE (local Postgres)

## Run locally

1) Start Postgres (choose one)

- **Docker Compose** (recommended)
  ```bash
  cd Abwab-BE
  docker compose -f docker-compose.local.yml up -d
  ```

- **System Postgres**
  - Install `postgresql` + start the service, then create DB/user matching your `DATABASE_URL`.

2) Configure env

- Copy `.env.example` → `.env` and set `DATABASE_URL`.
- Leave `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` empty to disable heatmaps routes.

3) Start API

```bash
cd Abwab-BE
python3 -m uvicorn main:app --host 0.0.0.0 --port 8001
```

4) Quick checks

```bash
curl http://127.0.0.1:8001/health
curl http://127.0.0.1:8001/health/db
```
