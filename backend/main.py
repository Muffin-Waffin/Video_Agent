from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import os
from pathlib import Path
import subprocess
from typing import Any, Literal
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import BaseModel, Field
import uvicorn

load_dotenv()

from agent.audio_generation.elevenlabs_audio import use_elevenlabs_api_key  # noqa: E402
from agent.llm import use_gemini_api_key  # noqa: E402
from agent.orchestrator import pipeline_app  # noqa: E402
from agent.shot_renderer import RENDERER_ROOT  # noqa: E402
from backend.auth import get_current_user, router as auth_router  # noqa: E402
from backend.storage import upload_media_if_configured  # noqa: E402
from backend.db import (  # noqa: E402
    create_run,
    delete_run as db_delete_run,
    get_run as db_get_run,
    init_db,
    list_runs as db_list_runs,
    rename_run as db_rename_run,
    update_run,
    user_owns_story,
)

OUT_ROOT = RENDERER_ROOT / "out"
FRONTEND_DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
FRONTEND_INDEX = FRONTEND_DIST / "index.html"
MAX_WORKERS = int(os.getenv("BACKEND_MAX_WORKERS", "4"))
_EXECUTOR = ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="video-agent")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield
    _EXECUTOR.shutdown(wait=False)


app = FastAPI(title="Video Agent API", version="0.1.0", lifespan=lifespan)

_cors_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "*").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_cors_origins != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")
app.include_router(auth_router)


class StartRunRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=2000)
    max_shots: int | None = Field(default=None, ge=1, le=50)
    skip_audio: bool = False
    skip_render: bool = False
    auto_approve: bool = False


class HitlDecisionRequest(BaseModel):
    decision: Literal["approve", "revise", "finish"]
    feedback: str | None = None


class RenameRunRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=200)


def _serialize_state(res: dict[str, Any]) -> dict[str, Any]:
    """Extract JSON-safe summary fields from LangGraph state."""
    script = res.get("script")
    return {
        "story_id": res.get("story_id"),
        "run_dir": res.get("run_dir"),
        "title": getattr(script, "title", None) if script else None,
        "audio_path": res.get("audio_path"),
        "audio_duration": res.get("audio_duration"),
        "words_json_path": res.get("words_json_path"),
        "characters_tsx_path": res.get("characters_tsx_path"),
        "current_shot_idx": res.get("current_shot_idx"),
        "total_planned_shots": len(res.get("shot_beats") or []),
        "approved_shots": res.get("approved_shots") or [],
        "full_comp_id": res.get("full_comp_id"),
        "final_mp4_path": res.get("final_mp4_path"),
    }


def _to_media_url(file_path: str | None) -> str | None:
    if not file_path:
        return None
    p = Path(file_path).resolve()
    out_resolved = OUT_ROOT.resolve()
    try:
        rel = p.relative_to(out_resolved)
        return f"/api/media/{rel.as_posix()}"
    except ValueError:
        return None


def _resolve_media_url(existing_url: str | None, file_path: str | None) -> str | None:
    if existing_url and (existing_url.startswith("http://") or existing_url.startswith("https://")):
        return existing_url
    return _to_media_url(file_path)


def _upload_run_media(serialized: dict[str, Any], story_id: str | None) -> None:
    if not story_id:
        return
    audio_url = upload_media_if_configured(
        serialized.get("audio_path"),
        story_id=story_id,
        public_id="voice",
        resource_type="video",
    )
    if audio_url:
        serialized["audio_url"] = audio_url

    final_url = upload_media_if_configured(
        serialized.get("final_mp4_path"),
        story_id=story_id,
        public_id="final_video",
        resource_type="video",
    )
    if final_url:
        serialized["final_mp4_url"] = final_url

    updated_shots = []
    for shot in serialized.get("approved_shots") or []:
        s = dict(shot)
        idx = s.get("shot_index", "x")
        if not s.get("still_url"):
            still_u = upload_media_if_configured(
                s.get("still_path"),
                story_id=story_id,
                public_id=f"shot_{idx}_still",
                resource_type="image",
            )
            if still_u:
                s["still_url"] = still_u
        if not s.get("mp4_url"):
            mp4_u = upload_media_if_configured(
                s.get("mp4_path"),
                story_id=story_id,
                public_id=f"shot_{idx}",
                resource_type="video",
            )
            if mp4_u:
                s["mp4_url"] = mp4_u
        updated_shots.append(s)
    serialized["approved_shots"] = updated_shots


def _execute_graph(
    thread_id: str,
    payload: dict[str, Any] | Command,
    gemini_api_key: str | None = None,
    elevenlabs_api_key: str | None = None,
) -> None:
    config = {"configurable": {"thread_id": thread_id}}
    try:
        with use_gemini_api_key(gemini_api_key), use_elevenlabs_api_key(elevenlabs_api_key):
            res = pipeline_app.invoke(payload, config=config)
        serialized = _serialize_state(res)
        story_id = res.get("story_id")
        run_dir = res.get("run_dir")
        _upload_run_media(serialized, story_id)

        if "__interrupt__" in res:
            info = dict(res["__interrupt__"][0].value)
            shot_num = info.get("shot_index", "x")
            cloud_still = (
                upload_media_if_configured(
                    info.get("still_path"),
                    story_id=story_id,
                    public_id=f"shot_{shot_num}_still",
                    resource_type="image",
                )
                if story_id
                else None
            )
            cloud_mp4 = (
                upload_media_if_configured(
                    info.get("mp4_path"),
                    story_id=story_id,
                    public_id=f"shot_{shot_num}",
                    resource_type="video",
                )
                if story_id
                else None
            )
            info["still_url"] = cloud_still or _to_media_url(info.get("still_path"))
            info["mp4_url"] = cloud_mp4 or _to_media_url(info.get("mp4_path"))
            update_run(
                thread_id,
                status="waiting_hitl",
                story_id=story_id,
                run_dir=run_dir,
                interrupt_info=info,
                result=serialized,
                error=None,
            )
        else:
            update_run(
                thread_id,
                status="completed",
                story_id=story_id,
                run_dir=run_dir,
                interrupt_info=None,
                result=serialized,
                error=None,
            )
    except Exception as exc:
        update_run(
            thread_id,
            status="error",
            interrupt_info=None,
            error=_format_pipeline_error(exc),
        )


def _enrich_run_response(run: dict[str, Any], include_artifacts: bool = False) -> dict[str, Any]:
    result = dict(run.get("result") or {})
    result["final_mp4_url"] = _resolve_media_url(result.get("final_mp4_url"), result.get("final_mp4_path"))
    result["audio_url"] = _resolve_media_url(result.get("audio_url"), result.get("audio_path"))
    enriched_shots = []
    for shot in result.get("approved_shots") or []:
        s = dict(shot)
        s["still_url"] = _resolve_media_url(s.get("still_url"), s.get("still_path"))
        s["mp4_url"] = _resolve_media_url(s.get("mp4_url"), s.get("mp4_path"))
        enriched_shots.append(s)
    result["approved_shots"] = enriched_shots

    payload: dict[str, Any] = {
        "thread_id": run["thread_id"],
        "user_id": run["user_id"],
        "topic": run["topic"],
        "status": run["status"],
        "story_id": run["story_id"],
        "interrupt": run["interrupt"],
        "result": result,
        "error": run["error"],
        "created_at": run["created_at"],
        "updated_at": run["updated_at"],
    }
    if include_artifacts:
        artifacts: dict[str, str] = {}
        if run.get("run_dir"):
            rdir = Path(run["run_dir"])
            for name in ("SCRIPT.md", "global.conf", "registry.json"):
                fp = rdir / name
                if fp.exists():
                    artifacts[name] = fp.read_text(encoding="utf-8")
        payload["artifacts"] = artifacts
    return payload


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def serve_frontend() -> FileResponse:
    if not FRONTEND_INDEX.exists():
        raise HTTPException(status_code=404, detail="Frontend index.html not found.")
    return FileResponse(FRONTEND_INDEX)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/runs")
def start_run(
    req: StartRunRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    x_gemini_api_key: str | None = Header(default=None, alias="X-Gemini-Api-Key"),
    x_elevenlabs_api_key: str | None = Header(default=None, alias="X-ElevenLabs-Api-Key"),
) -> dict[str, Any]:
    topic = req.topic.strip()
    if not topic:
        raise HTTPException(status_code=400, detail="Topic cannot be empty.")

    user_id = current_user["id"]
    thread_id = str(uuid4())
    create_run(thread_id=thread_id, user_id=user_id, topic=topic)

    payload = {
        "user_input": topic,
        "story_id_suffix": thread_id[:8],
        "max_shots": req.max_shots,
        "skip_audio": req.skip_audio,
        "skip_render": req.skip_render,
        "skip_preview": True,
        "auto_approve": req.auto_approve,
    }
    _EXECUTOR.submit(
        _execute_graph,
        thread_id,
        payload,
        x_gemini_api_key,
        x_elevenlabs_api_key,
    )
    return {"thread_id": thread_id, "user_id": user_id, "status": "running"}


@app.get("/api/runs")
def list_runs(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> list[dict[str, Any]]:
    runs = db_list_runs(current_user["id"])
    return [_enrich_run_response(r, include_artifacts=False) for r in runs]


@app.get("/api/runs/{thread_id}")
def get_run(
    thread_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    run = db_get_run(thread_id, current_user["id"])
    if not run:
        raise HTTPException(status_code=404, detail="Run not found.")
    return _enrich_run_response(run, include_artifacts=True)


@app.post("/api/runs/{thread_id}/hitl")
def submit_hitl(
    thread_id: str,
    req: HitlDecisionRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    x_gemini_api_key: str | None = Header(default=None, alias="X-Gemini-Api-Key"),
    x_elevenlabs_api_key: str | None = Header(default=None, alias="X-ElevenLabs-Api-Key"),
) -> dict[str, Any]:
    run = db_get_run(thread_id, user_id=current_user["id"])
    if not run:
        raise HTTPException(status_code=404, detail="Run not found.")
    if run["status"] != "waiting_hitl":
        raise HTTPException(
            status_code=400,
            detail=f"Run is not waiting for HITL (status={run['status']}).",
        )

    update_run(thread_id, status="running", interrupt_info=None)
    cmd = Command(resume={"decision": req.decision, "feedback": req.feedback})
    _EXECUTOR.submit(
        _execute_graph,
        thread_id,
        cmd,
        x_gemini_api_key,
        x_elevenlabs_api_key,
    )
    return {"thread_id": thread_id, "status": "running"}


@app.patch("/api/runs/{thread_id}")
def rename_run(
    thread_id: str,
    req: RenameRunRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, str]:
    new_topic = req.topic.strip()
    if not new_topic:
        raise HTTPException(status_code=400, detail="Title cannot be empty.")
    updated = db_rename_run(thread_id, current_user["id"], new_topic)
    if not updated:
        raise HTTPException(status_code=404, detail="Run not found.")
    return {"status": "updated", "thread_id": thread_id, "topic": new_topic}


@app.delete("/api/runs/{thread_id}")
def delete_run(
    thread_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, str]:
    deleted = db_delete_run(thread_id, current_user["id"])
    if not deleted:
        raise HTTPException(status_code=404, detail="Run not found.")
    return {"status": "deleted", "thread_id": thread_id}


@app.get("/api/stories")
def list_stories(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> list[dict[str, Any]]:
    runs = db_list_runs(current_user["id"])
    seen: set[str] = set()
    stories: list[dict[str, Any]] = []

    for run in runs:
        story_id = run.get("story_id")
        if not story_id or story_id in seen:
            continue
        seen.add(story_id)

        run_res = run.get("result") or {}
        story_out = OUT_ROOT / story_id
        pipe_dir = story_out / "pipeline"
        shots_dir = story_out / "shots"

        shots = []
        if run_res.get("approved_shots"):
            for s in run_res["approved_shots"]:
                shots.append(
                    {
                        "name": f"shot_{int(s.get('shot_index', 0)):02d}",
                        "mp4_url": _resolve_media_url(s.get("mp4_url"), s.get("mp4_path")),
                        "still_url": _resolve_media_url(s.get("still_url"), s.get("still_path")),
                    }
                )
        elif shots_dir.exists():
            for mp4 in sorted(shots_dir.glob("shot_*.mp4")):
                if "_video_only" in mp4.name:
                    continue
                still = shots_dir / f"{mp4.stem}_still.png"
                shots.append(
                    {
                        "name": mp4.stem,
                        "mp4_url": _to_media_url(str(mp4)),
                        "still_url": _to_media_url(str(still)) if still.exists() else None,
                    }
                )

        final_mp4 = story_out / "final_video.mp4"
        final_url = _resolve_media_url(
            run_res.get("final_mp4_url"),
            str(final_mp4) if final_mp4.exists() else None,
        )
        if not final_url and not shots and not story_out.is_dir():
            continue

        stories.append(
            {
                "story_id": story_id,
                "thread_id": run["thread_id"],
                "topic": run["topic"],
                "status": run["status"],
                "final_mp4_url": final_url,
                "shots": shots,
                "has_script": (pipe_dir / "SCRIPT.md").exists(),
                "has_audio": bool(run_res.get("audio_url")) or (pipe_dir / "voice.wav").exists(),
            }
        )
    return stories


@app.get("/api/media/{filepath:path}")
def serve_media(
    filepath: str,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> FileResponse:
    out_resolved = OUT_ROOT.resolve()
    target = (OUT_ROOT / filepath).resolve()
    if out_resolved not in target.parents:
        raise HTTPException(status_code=403, detail="Access denied.")

    rel_parts = target.relative_to(out_resolved).parts
    if not rel_parts or not user_owns_story(current_user["id"], rel_parts[0]):
        raise HTTPException(status_code=403, detail="Access denied.")

    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Media file not found.")
    return FileResponse(target)


@app.post("/api/remotion-studio")
def launch_remotion_studio(
    _: dict[str, Any] = Depends(get_current_user),
) -> dict[str, str]:
    subprocess.Popen(
        ["npx", "remotion", "studio"],
        cwd=str(RENDERER_ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return {"url": "http://localhost:3000", "status": "launching"}


def main() -> None:
    uvicorn.run(
        "backend.main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        reload=False,
    )


if __name__ == "__main__":
    main()
