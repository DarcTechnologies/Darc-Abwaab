from fastapi import APIRouter, UploadFile, File, Form, BackgroundTasks, HTTPException
from fastapi import Depends
from pydantic import UUID4
from typing import Optional
from pathlib import Path
import os
import shutil
import sys
import uuid
import traceback
import importlib.util

from sqlalchemy.ext.asyncio import AsyncSession
from app.core.db import get_session as get_db
from app.core.config import settings
from app.core.security import require_auth
from app.core.storage import storage_client  # Added storage client for GCS fetching

router = APIRouter(prefix="/process", tags=["processing"])

# In-memory job store
_JOBS = {}


def _resolve_abwaab_dir(current_file: Path) -> Path:
    # current file: Abwab-BE/app/routers/process.py
    # Abwaab is sibling to Abwab-BE under the same parent
    be_dir = current_file.resolve().parents[2]  # .../Abwab-BE
    project_root = be_dir.parent                 # .../
    abwaab_dir = project_root / "Abwaab"
    if not abwaab_dir.exists():
        raise FileNotFoundError(f"Abwaab directory not found at {abwaab_dir}")
    return abwaab_dir


def _background_run(job_id: str, input_path: Path, match_id: str, model_path: Path,
                    device: str = "cpu", blob_name: str = None):
    try:
        _JOBS[job_id] = {"status": "downloading", "input": blob_name or str(input_path)}
        
        # If we have a blob_name, we need to download it first
        if blob_name:
            if not storage_client.download_blob(blob_name, str(input_path)):
                raise RuntimeError(f"Failed to download video from GCS: {blob_name}")
        
        _JOBS[job_id]["status"] = "running"
        abwaab_dir = _resolve_abwaab_dir(Path(__file__))
        # ensure Abwaab is importable (avoid clobbering backend imports)
        if str(abwaab_dir) not in sys.path:
            sys.path.insert(0, str(abwaab_dir))
        # set env for emitters
        os.environ["ABWAAB_API_BASE"] = os.environ.get("ABWAAB_API_BASE", "http://localhost:8000")
        # Bridge backend API_KEY to Abwaab emitter key if not already set
        if not os.environ.get("ABWAAB_API_KEY"):
            if settings.api_key:
                os.environ["ABWAAB_API_KEY"] = settings.api_key
            elif os.environ.get("API_KEY"):
                os.environ["ABWAAB_API_KEY"] = os.environ.get("API_KEY")
            else:
                print("[WARN] ABWAAB_API_KEY not set and no API_KEY available; ingestion will be skipped")
        os.environ["ABWAAB_MATCH_ID"] = str(match_id)

        # Import Abwaab/main.py explicitly by path to avoid name collision with Abwab-BE/main.py
        # Also purge cached Abwaab modules so changes are picked up without restarting the API.
        # Note: We keep utils.* modules to avoid import errors
        for mod in [
            "main",  # defensive; we import by path below
            "yolo_inference",
            "video_utils",
            "tracking",
            "passing",
            "player_distance_speed",
            "sports",
            "sports.configs.soccer",
            "sports.common.view",
            "sports.annotators.soccer",
        ]:
            sys.modules.pop(mod, None)

        abwaab_main_path = abwaab_dir / "main.py"
        spec = importlib.util.spec_from_file_location(f"abwaab_main_{job_id}", abwaab_main_path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Failed to load Abwaab main module from {abwaab_main_path}")
        abwaab_main = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(abwaab_main)  # type: ignore[attr-defined]
        run_single = getattr(abwaab_main, "run_single", None)
        if run_single is None:
            raise RuntimeError("Abwaab/main.py does not define run_single")
        out_dir = abwaab_dir / "output_videos"
        run_single(input_path=str(input_path),
                   output_folder=str(out_dir),
                   model_path=str(model_path),
                   device=device)

        _JOBS[job_id]["status"] = "completed"
        _JOBS[job_id]["output_dir"] = str(out_dir)
    except Exception as e:
        _JOBS[job_id] = {
            "status": "failed",
            "error": str(e),
            "trace": traceback.format_exc(),
        }


def _resolve_match_blob(match_id: UUID4) -> str:
    """
    Resolves match_id to a GCS blob path.
    Convention: matches/{match_id}.mp4
    """
    return f"matches/{match_id}.mp4"


@router.post("/start")
async def start_processing(
    background_tasks: BackgroundTasks,
    match_id: UUID4 = Form(...),
    device: str = Form("cpu"),
    api_key: str = require_auth(),
    db: AsyncSession = Depends(get_db),
):
    """
    Start processing for a match video stored in GCS.
    Resolves match_id to a GCS blob path, downloads it to Abwaab/input_videos,
    and launches background processing.
    """
    try:
        abwaab_dir = _resolve_abwaab_dir(Path(__file__))
        input_dir = abwaab_dir / "input_videos"
        model_default = abwaab_dir / "models" / "best_2025_12_08.pt"
        input_dir.mkdir(parents=True, exist_ok=True)

        # 1. Resolve match_id to blob_name
        blob_name = _resolve_match_blob(match_id)
        
        # 2. Prepare local target path
        target_name = f"gcs_{match_id.hex}.mp4"
        target_path = input_dir / target_name

        job_id = uuid.uuid4().hex
        
        # 3. Launch background task (Download + Process)
        background_tasks.add_task(
            _background_run,
            job_id=job_id,
            input_path=target_path,
            match_id=str(match_id),
            model_path=model_default,
            device=device,
            blob_name=blob_name
        )
        
        _JOBS[job_id] = {"status": "queued", "match_id": str(match_id), "blob": blob_name}
        return {
            "job_id": job_id, 
            "status": "queued", 
            "match_id": str(match_id), 
            "blob": blob_name,
            "local_target": str(target_path)
        }
    except Exception as e:
        logger.error(f"Error starting processing for match {match_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/status/{job_id}")
async def job_status(job_id: str, api_key: str = require_auth()):
    j = _JOBS.get(job_id)
    if not j:
        raise HTTPException(status_code=404, detail="job not found")
    return j
