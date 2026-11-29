from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Literal, NotRequired, TypedDict

from dotenv import load_dotenv
from langchain_core.prompts import ChatPromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_nvidia_ai_endpoints import ChatNVIDIA
from pydantic import BaseModel, Field

from agents.models import AssetDescBatch, ShotBatch, StoryScriptModel
from agents.video_generation.asset import ASSET_CATALOGUE
from agents.video_generation.asset_manifest import (
    RENDERER_ROOT,
    STORIES_ROOT,
    build_asset_manifest,
    load_component_catalogue,
    slugify_story_id,
    write_asset_manifest,
)

load_dotenv()


class SceneBeat2D(BaseModel):
    beat_id: int
    a: int = Field(description="Start frame (30 fps)")
    b: int = Field(description="End frame (30 fps)")
    narration_line: str = Field(description="Exact spoken phrase for this beat.")
    palette: Literal["day", "golden", "night_neon", "studio"] = "day"
    visual_composition: str = Field(description="Detailed 2D layout: background, foreground/midground SVG props, exact x/y staging, and colors.")
    character_staging: str = Field(description="BeanCharacter2D positions, motion (walk/jump/recoil), armPose (reach/hold/raise), held prop, and expression.")
    camera_move: str = Field(description="Zoom/pan/shake choreography.")


class ScenePlan2D(BaseModel):
    total_frames: int
    beats: list[SceneBeat2D]


class GeneratedReactScene(BaseModel):
    total_frames: int = Field(description="Total frames at 30 fps (must equal REQUIRED_TOTAL_FRAMES).")
    story_scene_tsx: str = Field(
        description="Complete valid TypeScript React component file StoryScene.tsx exporting TOTAL_FRAMES and StoryScene."
    )


class VideoGenState(TypedDict):
    script: StoryScriptModel
    assets: AssetDescBatch
    selected_assets: NotRequired[list[str]]
    shot_direction: ShotBatch
    audio_duration: NotRequired[float | str]
    words_json_path: NotRequired[str]
    story_id: NotRequired[str]
    story_dir: NotRequired[str]
    validation_ok: NotRequired[bool]
    validation_errors: NotRequired[list[str]]


primary_llm = ChatNVIDIA(
    model="nvidia/nemotron-3-ultra-550b-a55b",
    api_key=os.getenv("NVIDIA_API_KEY"),
    temperature=1,
    top_p=0.95,
    max_tokens=16384,
    chat_template_kwargs={"enable_thinking": True},
)
fallback_llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash",
    temperature=0.3,
)


def make_structured_llm(schema):
    return (
        primary_llm.with_structured_output(schema)
        .with_retry(stop_after_attempt=6, wait_exponential_jitter=True)
        .with_fallbacks([fallback_llm.with_structured_output(schema)])
    )

scene_plan_prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """You are a Lead Storyboard & Scene Planner for vertical (1080x1920, 30 fps) 2D cartoon shorts.
Break the SCRIPT into **14 to 20 short, punchy beats (45-90 frames / 1.5-3s each)** covering `0..REQUIRED_TOTAL_FRAMES` timed to `WORD_TIMINGS`:
- For each beat, specify the exact `narration_line`, `palette`, asymmetric `visual_composition` (exact story-specific SVG objects to draw from `ASSET_DESCRIPTIONS`), `character_staging` (moving characters interacting with props), and `camera_move`.""",
        ),
        (
            "human",
            """TITLE: {title}
REQUIRED_TOTAL_FRAMES: {required_total_frames}
SCRIPT: {script_text}
WORD_TIMINGS: {word_timings}
ASSET_DESCRIPTIONS: {asset_descriptions}
SHOT_PLAN: {shot_plan}""",
        ),
    ]
)

scene_plan_chain = scene_plan_prompt | make_structured_llm(ScenePlan2D)

react2d_prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """You are an expert Remotion + React + SVG Cartoon Director for vertical (1080x1920, 30 fps) animated story shorts.
Write a bespoke, self-contained `StoryScene.tsx` file that visually illustrates EVERY beat of the narration with custom, story-accurate 2D SVG art, props, backgrounds, and expressive characters timed to `WORD_TIMINGS`.

EXACT IMPORTS & EXPORTS REQUIRED IN `StoryScene.tsx`:
- `import React from "react";`
- `import {{ AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig }} from "remotion";`
- `import {{ BeanCharacter2D, INK, PALETTES, lerp }} from "./Character2D";`
- `export const TOTAL_FRAMES = <REQUIRED_TOTAL_FRAMES>;`
- `export const StoryScene: React.FC = () => {{ ... }};`

VISUAL & PACING RULES:
1. Break `0..REQUIRED_TOTAL_FRAMES` into **14 to 20 short, punchy beats (45-90 frames / 1.5-3s each)**, switching cleanly at exact `WORD_TIMINGS` frames (`frame >= f0 && frame < f1`).
2. Draw **bespoke, recognizable SVG illustrations** for each beat's exact subject (e.g., if the script mentions a Link Trainer cockpit, draw a wooden sphere cockpit with gauges and pulleys; if it mentions a monitor/OLED, draw a detailed screen with glowing pixels; if it mentions hyperinflation, draw overflowing coin piles and spiking charts).
3. Use `BeanCharacter2D` for characters, placing them asymmetrically (`x` in `220..860`, `y` around `1350`), walking/jumping/recoiling, with `armPose` (`"reach"`, `"hold"`, `"raise"`, `"swing"`) and optional child SVG props in their hand (`<BeanCharacter2D ...><rect .../></BeanCharacter2D>`).
4. Always wrap the scene in `<svg width="100%" height="100%" viewBox="0 0 1080 1920" preserveAspectRatio="xMidYMid meet">` with a `<g transform={{...}}>` camera pan/zoom/shake so everything stays 100% centered and in-bounds.
5. Use `PALETTES.day`, `PALETTES.golden`, `PALETTES.night_neon`, or `PALETTES.studio` for high-contrast backgrounds against `#241726` (`INK`) outlines.
6. No TypeScript `any` errors—ensure all props and variables are properly typed.""",
        ),
        (
            "human",
            """TITLE: {title}
REQUIRED_TOTAL_FRAMES: {required_total_frames}
SCRIPT: {script_text}
WORD_TIMINGS: {word_timings}
SCENE_PLAN: {scene_plan}""",
        ),
    ]
)

react2d_chain = react2d_prompt | make_structured_llm(GeneratedReactScene)

REACT2D_TEMPLATE_DIR = RENDERER_ROOT / "src" / "videos" / "react2d_engine"


def write_story_2d_files(story_id: str, scene: GeneratedReactScene, required_total_frames: int) -> Path:
    """Copy Character2D.tsx to renderer/src/videos/<story_id>/, write StoryScene.tsx, and register in Root.tsx."""
    story_dir = RENDERER_ROOT / "src" / "videos" / story_id
    story_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REACT2D_TEMPLATE_DIR / "Character2D.tsx", story_dir / "Character2D.tsx")
    (story_dir / "StoryScene.tsx").write_text(scene.story_scene_tsx, encoding="utf-8")
    total = max(scene.total_frames, required_total_frames)
    register_story_in_root(story_id, duration_in_frames=total, export_name="StoryScene", entry_file="StoryScene")
    return story_dir


def register_story_in_root(
    story_id: str,
    duration_in_frames: int = 2010,
    export_name: str = "BridgeShort",
    entry_file: str = "Bridge",
) -> None:
    """Register <Composition id={comp_id}> in renderer/src/Root.tsx if not already present."""
    root_path = RENDERER_ROOT / "src" / "Root.tsx"
    if not root_path.exists():
        return
    text = root_path.read_text(encoding="utf-8")
    comp_id = story_id.replace("_", "-")
    comp_name = "".join(part.capitalize() for part in story_id.split("_") if part) or "GeneratedStory"
    import_line = f'import {{ {export_name} as {comp_name} }} from "./videos/{story_id}/{entry_file}";'
    if f'id="{comp_id}"' in text:
        text = re.sub(
            rf'(id="{re.escape(comp_id)}"\s+component=\{{{re.escape(comp_name)}\}}\s+durationInFrames=\{{)\d+(\}})',
            rf"\g<1>{duration_in_frames}\g<2>",
            text,
        )
        root_path.write_text(text, encoding="utf-8")
        return

    if import_line not in text:
        text = text.replace(
            'import { BridgeShort } from "./videos/bridge/Bridge";',
            f'import {{ BridgeShort }} from "./videos/bridge/Bridge";\n{import_line}',
        )

    comp_block = (
        f'      <Composition\n'
        f'        id="{comp_id}"\n'
        f'        component={{{comp_name}}}\n'
        f'        durationInFrames={{{duration_in_frames}}}\n'
        f'        fps={{30}}\n'
        f'        width={{1080}}\n'
        f'        height={{1920}}\n'
        f'      />\n'
    )
    text = text.replace("    </>", f"{comp_block}    </>")
    root_path.write_text(text, encoding="utf-8")


def open_preview_studio() -> str:
    """Launch Remotion Studio in renderer/ for live interactive preview instead of rendering MP4."""
    print("Launching Remotion Studio preview at http://localhost:3000 ...")
    subprocess.run(["npx", "remotion", "studio"], cwd=str(RENDERER_ROOT), check=True)
    return "http://localhost:3000"


def render_and_mux_video(story_id: str, audio_path: str | None = None) -> str:
    """Render the Remotion composition to MP4 and mux with voiceover audio via ffmpeg."""
    comp_id = story_id.replace("_", "-")
    out_dir = RENDERER_ROOT / "out" / story_id
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_mp4 = out_dir / "video.mp4"
    final_mp4 = out_dir / "final.mp4"

    subprocess.run(
        [
            "npx",
            "remotion",
            "render",
            "src/index.ts",
            comp_id,
            str(raw_mp4),
            "--codec",
            "h264",
            "--crf",
            "16",
            "--scale",
            "0.6666666666666666",
            "--concurrency",
            "1",
            "--timeout",
            "120000",
        ],
        cwd=str(RENDERER_ROOT),
        check=True,
    )

    if audio_path and Path(audio_path).exists():
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(raw_mp4),
                "-i",
                str(audio_path),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "copy",
                "-shortest",
                str(final_mp4),
            ],
            check=True,
        )
        return str(final_mp4)

    return str(raw_mp4)


def validate_renderer_typescript() -> tuple[bool, list[str]]:
    """Run TypeScript typecheck in renderer/ if node_modules is installed."""
    if not (RENDERER_ROOT / "node_modules").exists():
        return True, ["Skipped tsc: renderer/node_modules not installed yet."]

    proc = subprocess.run(
        ["npx", "tsc", "--noEmit"],
        cwd=str(RENDERER_ROOT),
        capture_output=True,
        text=True,
    )
    if proc.returncode == 0:
        return True, []
    errors = [line for line in (proc.stdout + "\n" + proc.stderr).splitlines() if line.strip()]
    return False, errors


def video_generation_node(state: VideoGenState) -> dict[str, Any]:
    """LangGraph node: build manifest, generate TSX, and validate."""
    script = state["script"]
    story_id = state.get("story_id") or slugify_story_id(script.title)

    manifest = build_asset_manifest(
        story_id=story_id,
        selected_asset_ids=state.get("selected_assets", []),
        missing_assets=state.get("assets"),
        catalogue_records=ASSET_CATALOGUE,
    )
    write_asset_manifest(story_id, manifest)

    words_timings = "[]"
    last_word_frame = 0
    words_path = state.get("words_json_path")
    if words_path and Path(words_path).exists():
        raw_words = json.loads(Path(words_path).read_text(encoding="utf-8"))
        words_timings = " ".join(f"{w['word']}@{w['start_frame']}" for w in raw_words)
        if raw_words:
            last_word_frame = int(raw_words[-1].get("end_frame", 0))

    audio_dur = float(state.get("audio_duration") or 0)
    required_total_frames = max(int(round(audio_dur * 30)) + 15, last_word_frame + 15, 300)

    asset_descs = state["assets"].model_dump_json() if state.get("assets") else "{}"
    scene_plan: ScenePlan2D = scene_plan_chain.invoke(
        {
            "title": script.title,
            "required_total_frames": required_total_frames,
            "script_text": script.script,
            "word_timings": words_timings,
            "asset_descriptions": asset_descs,
            "shot_plan": state["shot_direction"].model_dump_json(),
        }
    )

    scene: GeneratedReactScene = react2d_chain.invoke(
        {
            "title": script.title,
            "required_total_frames": required_total_frames,
            "script_text": script.script,
            "word_timings": words_timings,
            "scene_plan": scene_plan.model_dump_json(),
        }
    )

    story_dir = write_story_2d_files(story_id, scene, required_total_frames)
    ok, errors = validate_renderer_typescript()

    # Self-heal up to 2 times if tsc reports errors in StoryScene.tsx
    for _ in range(2):
        if ok:
            break
        err_text = "\n".join(errors[:20])
        scene = react2d_chain.invoke(
            {
                "title": f"{script.title}\n\nFIX THESE TYPESCRIPT ERRORS IN StoryScene.tsx:\n{err_text}",
                "required_total_frames": required_total_frames,
                "script_text": script.script,
                "word_timings": words_timings,
                "scene_plan": scene_plan.model_dump_json(),
            }
        )
        story_dir = write_story_2d_files(story_id, scene, required_total_frames)
        ok, errors = validate_renderer_typescript()

    # Render 3 verification stills (start, mid, late) to catch blank/broken frames before full render
    stills_dir = RENDERER_ROOT / "out" / story_id / "stills"
    stills_dir.mkdir(parents=True, exist_ok=True)
    comp_id = story_id.replace("_", "-")
    for frame_idx in (15, max(30, required_total_frames // 2), max(45, int(required_total_frames * 0.85))):
        subprocess.run(
            [
                "npx",
                "remotion",
                "still",
                "src/index.ts",
                comp_id,
                str(stills_dir / f"frame_{frame_idx}.png"),
                "--frame",
                str(frame_idx),
                "--scale",
                "0.5",
            ],
            cwd=str(RENDERER_ROOT),
            capture_output=True,
        )

    return {
        "story_id": story_id,
        "story_dir": str(story_dir),
        "validation_ok": ok,
        "validation_errors": errors,
    }
