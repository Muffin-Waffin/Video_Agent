from __future__ import annotations

import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from langgraph.types import Command
from pydantic import BaseModel

load_dotenv()

from agents.single_shot_pipeline.orchestrator import pipeline_app
from agents.single_shot_pipeline.shot_renderer import RENDERER_ROOT

STATIC_DIR = Path(__file__).parent / "static"
OUT_ROOT = RENDERER_ROOT / "out"

app = FastAPI(title="Single-Shot Video Agent UI")


class StartRunRequest(BaseModel):
    topic: str
    max_shots: int | None = None
    skip_audio: bool = False
    auto_approve: bool = False


class HitlDecisionRequest(BaseModel):
    decision: Literal["approve", "revise", "finish"]
    feedback: str | None = None


@dataclass
class RunSession:
    thread_id: str
    topic: str
    status: Literal["running", "waiting_hitl", "completed", "error"] = "running"
    story_id: str | None = None
    run_dir: str | None = None
    interrupt_info: dict[str, Any] | None = None
    result: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


_RUNS: dict[str, RunSession] = {}
_LOCK = threading.Lock()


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


def _execute_graph(session: RunSession, initial_input: dict[str, Any] | Command) -> None:
    config = {"configurable": {"thread_id": session.thread_id}}
    try:
        res = pipeline_app.invoke(initial_input, config=config)
        with _LOCK:
            session.result = _serialize_state(res)
            session.story_id = res.get("story_id")
            session.run_dir = res.get("run_dir")
            if "__interrupt__" in res:
                info = dict(res["__interrupt__"][0].value)
                info["still_url"] = _to_media_url(info.get("still_path"))
                info["mp4_url"] = _to_media_url(info.get("mp4_path"))
                session.interrupt_info = info
                session.status = "waiting_hitl"
            else:
                session.interrupt_info = None
                session.status = "completed"
    except Exception as exc:
        with _LOCK:
            session.status = "error"
            session.error = str(exc)


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    html_path = STATIC_DIR / "index.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


@app.post("/api/runs")
def start_run(req: StartRunRequest) -> dict[str, Any]:
    topic = req.topic.strip()
    if not topic:
        raise HTTPException(status_code=400, detail="Topic cannot be empty.")

    thread_id = str(uuid4())
    session = RunSession(thread_id=thread_id, topic=topic)
    with _LOCK:
        _RUNS[thread_id] = session

    payload = {
        "user_input": topic,
        "max_shots": req.max_shots,
        "skip_audio": req.skip_audio,
        "skip_render": False,
        "skip_preview": True,
        "auto_approve": req.auto_approve,
    }
    t = threading.Thread(target=_execute_graph, args=(session, payload), daemon=True)
    t.start()
    return {"thread_id": thread_id, "status": session.status}


@app.get("/api/runs/{thread_id}")
def get_run(thread_id: str) -> dict[str, Any]:
    with _LOCK:
        session = _RUNS.get(thread_id)
        if not session:
            raise HTTPException(status_code=404, detail="Run not found.")

        result = dict(session.result)
        result["final_mp4_url"] = _to_media_url(result.get("final_mp4_path"))
        result["audio_url"] = _to_media_url(result.get("audio_path"))
        for s in result.get("approved_shots") or []:
            s["still_url"] = _to_media_url(s.get("still_path"))
            s["mp4_url"] = _to_media_url(s.get("mp4_path"))

        artifacts: dict[str, str] = {}
        if session.run_dir:
            rdir = Path(session.run_dir)
            for name in ("SCRIPT.md", "global.conf", "registry.json"):
                fp = rdir / name
                if fp.exists():
                    artifacts[name] = fp.read_text(encoding="utf-8")

        return {
            "thread_id": session.thread_id,
            "topic": session.topic,
            "status": session.status,
            "story_id": session.story_id,
            "interrupt": session.interrupt_info,
            "result": result,
            "artifacts": artifacts,
            "error": session.error,
        }


@app.post("/api/runs/{thread_id}/hitl")
def submit_hitl(thread_id: str, req: HitlDecisionRequest) -> dict[str, Any]:
    with _LOCK:
        session = _RUNS.get(thread_id)
        if not session:
            raise HTTPException(status_code=404, detail="Run not found.")
        if session.status != "waiting_hitl":
            raise HTTPException(status_code=400, detail=f"Run is not waiting for HITL (status={session.status}).")
        session.status = "running"
        session.interrupt_info = None

    cmd = Command(resume={"decision": req.decision, "feedback": req.feedback})
    t = threading.Thread(target=_execute_graph, args=(session, cmd), daemon=True)
    t.start()
    return {"thread_id": thread_id, "status": "running"}


@app.get("/api/stories")
def list_stories() -> list[dict[str, Any]]:
    if not OUT_ROOT.exists():
        return []
    stories: list[dict[str, Any]] = []
    for d in sorted(OUT_ROOT.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not d.is_dir():
            continue
        pipe_dir = d / "pipeline"
        if not pipe_dir.exists():
            continue
        shots_dir = d / "shots"
        shots = []
        if shots_dir.exists():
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
        final_mp4 = d / "final_video.mp4"
        stories.append(
            {
                "story_id": d.name,
                "final_mp4_url": _to_media_url(str(final_mp4)) if final_mp4.exists() else None,
                "shots": shots,
                "has_script": (pipe_dir / "SCRIPT.md").exists(),
                "has_audio": (pipe_dir / "voice.wav").exists(),
            }
        )
    return stories


@app.get("/api/media/{filepath:path}")
def serve_media(filepath: str) -> FileResponse:
    target = (OUT_ROOT / filepath).resolve()
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Media file not found.")
    if OUT_ROOT.resolve() not in target.parents:
        raise HTTPException(status_code=403, detail="Access denied.")
    return FileResponse(target)


@app.post("/api/remotion-studio")
def launch_remotion_studio() -> dict[str, str]:
    subprocess.Popen(
        ["npx", "remotion", "studio"],
        cwd=str(RENDERER_ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return {"url": "http://localhost:3000", "status": "launching"}


def main() -> None:
    uvicorn.run(
        "agents.single_shot_pipeline.web.server:app",
        host="127.0.0.1",
        port=8000,
        reload=False,
    )


if __name__ == "__main__":
    main()
