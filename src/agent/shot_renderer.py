from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from langchain_core.prompts import ChatPromptTemplate

from agent.llm import get_gemini_llm
from agent.models import (
    GeneratedSingleShotScene,
    ShotGenerationSpec,
)
from agent.global_config import GlobalConfig
from agent.registry import Registry

REPO_ROOT = Path(__file__).resolve().parents[2]
RENDERER_ROOT = REPO_ROOT / "renderer"

_TSX_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """You are an expert Remotion + Three.js (`@remotion/three` + `@react-three/fiber`) + React/SVG Cartoon Director.
Generate a bespoke, self-contained `{shot_filename}` file that visually renders ONE `ShotGenerationSpec` at `{width}x{height}`, `{fps} fps`, for exactly `{total_frames}` frames using a **hybrid 3D Three.js world + 2D React/SVG character** architecture ("2D cartoon characters in a colorful 3D world").

EXACT IMPORTS & EXPORTS REQUIRED IN `{shot_filename}`:
- `import React from "react";`
- `import * as THREE from "three";`
- `import {{ AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig }} from "remotion";`
- `import {{ ThreeCanvas }} from "@remotion/three";`
- `import {{ useThree }} from "@react-three/fiber";`
- `import {{ RegistryCharacter, INK, PALETTES, lerp }} from "{characters_import_path}";`
- `export const TOTAL_FRAMES = {total_frames};`
- `export const SingleShotScene: React.FC = () => {{ ... }};`

ARCHITECTURE & IMPLEMENTATION RULES:
1. **Root Structure**:
   Wrap the scene in `<AbsoluteFill>` with two stacked layers:
   - **Layer 1 (3D Three.js World)**: `<ThreeCanvas width={{{width}}} height={{{height}}} camera={{{{ fov: 45, near: 0.1, far: 500, position: [0, 2.0, 8] }}}}>`
     - Inside `<ThreeCanvas>`, render:
       - `<color attach="background" args={{[...]}} />` and `<fog attach="fog" args={{[...]}} />` matching `shot_spec.environment.atmosphere` and `shot_spec.visual_style.color_palette`.
       - Lighting matching `shot_spec.lighting` with **BRIGHT, HIGH-KEY ILLUMINATION**: use `<ambientLight intensity={{1.0}} />` (at least `0.85–1.25`), `<hemisphereLight intensity={{0.9}} />` (bright sky/ground bounce), and `<directionalLight intensity={{2.0}} />` (`1.6–2.5` with `key_light_direction` and `color_temperature`), plus luminous sky/background/fog colors so the 3D world is never dark, murky, or underexposed.
       - A `<CameraRig frame={{frame}} />` component using `useThree()` that updates `camera.position` and `camera.lookAt(...)` deterministically from `frame` (NO `useFrame`!) to implement `shot_spec.camera` (`movement_type`, `movement_direction`, `movement_intensity`).
       - Detailed 3D environment & props (`shot_spec.environment` + `shot_spec.props`) built with Three.js meshes (`<group>`, `<mesh>`, `<boxGeometry>`, `<cylinderGeometry>`, `<sphereGeometry>`, `<coneGeometry>`, `<planeGeometry>`, `<meshStandardMaterial>`, `<meshToonMaterial>`) animated deterministically from `frame`.
       - **PHYSICAL SCALE (1 unit = 1 meter)**: Size all 3D objects realistically relative to a `1.75 m` tall character: road width `4.5–6 m`, fence posts `1.1 m` tall, vintage cars `3.8 m x 1.6 m x 1.5 m`, trees `4–6 m` tall, buildings `5–8 m` tall, small props `0.3–1.0 m`. Never make trees/fences/props oversized giants or microscopic.
   - **Layer 2 (2D React/SVG Characters & Overlays)**:
     `<AbsoluteFill style={{{{ pointerEvents: "none" }}}}>` containing `<svg width="100%" height="100%" viewBox="0 0 {width} {height}" preserveAspectRatio="xMidYMid meet">`.
2. **3D-to-2D Perspective Projection & Grounding (CRITICAL FOR CHARACTER PLACEMENT & SIZE)**:
   Characters MUST be locked to the 3D ground plane (`wy = 0`) and projected through the exact same `THREE.PerspectiveCamera` used by `<ThreeCanvas>`:
   - Define a shared `getCameraState(frame: number): {{ pos: [number, number, number]; look: [number, number, number]; fov: number }}` function used by BOTH `<CameraRig frame={{frame}} />` (inside `<ThreeCanvas>`) AND `projectWorldToScreen(wx, wy, wz, frame)`:
     ```ts
     const projCam = new THREE.PerspectiveCamera(fov, {width} / {height}, 0.1, 500);
     projCam.position.set(...pos);
     projCam.lookAt(...look);
     projCam.updateMatrixWorld();
     const v = new THREE.Vector3(wx, wy, wz).project(projCam);
     const screenX = (v.x * 0.5 + 0.5) * {width};
     const screenY = (-v.y * 0.5 + 0.5) * {height};
     const dist = projCam.position.distanceTo(new THREE.Vector3(wx, wy, wz));
     // Calibrated for 1.75m human at fov=45 on 1080x1920 (~260px base character height):
     const perspectiveScale = (15.6 / Math.max(dist, 1.5)) * baseScale;
     ```
   - Map each entity's `screen_position` and `depth_layer` to 3D world coordinates `[wx, 0, wz]` on the ground plane so hero characters are clearly framed (camera typically around `z = 7..9`, `y = 1.8..2.4` looking at `[0, 1.0, 0]`; `foreground`: `wz` in `2..4.5`, `middle ground`: `wz` in `-2..2`, `background`: `wz` in `-10..-3`, `wx` from `(screen_position.x - 0.5) * 6`). Hero characters at `dist ≈ 6..9 m` will naturally render `450–680 px` tall (`scale ≈ 1.7–2.6`).
   - Render a 3D contact shadow disc (`<mesh position={{[wx, 0.02, wz]}} rotation={{[-Math.PI / 2, 0, 0]}}>`) on the 3D ground under each character, and sort the projected 2D characters by `dist` descending (furthest first) before rendering `<RegistryCharacter x={{screenX}} y={{screenY}} scale={{perspectiveScale}} ... />`!
   - Remember: `<RegistryCharacter>` has its feet anchored at local `y = 0`, so `(screenX, screenY)` places their feet directly on the 3D ground point `(wx, 0, wz)` (if a character is lying/collapsed on the ground, rotate or offset slightly at `wy = 0`).
3. **Characters (`shot_spec.entities`)**:
   Implement every `entity` in `shot_spec.entities` inside the Layer 2 `<svg>` using `<RegistryCharacter ... />` imported from `{characters_import_path}`.
   EXACT `RegistryCharacter` PROPS (DO NOT invent props like `facingLeft`, `shirtColor`, etc.):
   - `entityId`: string (exact canonical `entity.entity_id`, e.g. `"char_thomas_hicks"`)
   - `x`: number (projected `screenX`)
   - `y`: number (projected `screenY`)
   - `scale`: number (projected `perspectiveScale`)
   - `facing`: `1 | -1` (`1` for right, `-1` for left — NEVER use `facingLeft`)
   - `expr`: `"neutral" | "shock" | "smug" | "angry" | "happy" | "exhausted"`
   - `motion`: `"idle" | "walk" | "jump" | "recoil" | "stumble"`
   - `armPose`: `"swing" | "reach" | "hold" | "raise"`
   - `frame`: number (REQUIRED: pass `frame={{frame}}` from `useCurrentFrame()`, or `frame={{frame + phaseOffset}}` when instancing multiple characters in a crowd so walk/blink cycles are desynchronized)
   - `progress`: number (`0..1`, optional)
   - MULTI-INSTANCE / CROWD RENDERING (`crowd_count > 1`):
     If an entity in `shot_spec.entities` has `crowd_count > 1` (e.g. `crowd_count: 30` for 32 runners, or multiple entries sharing the same `entity_id`), you MUST generate a deterministic array of **all `crowd_count` instances** arranged according to `crowd_formation` in 3D world space `[wx, 0, wz]` (for example, a staggered pack of runners receding along `wz` from `3` down to `-18` and `wx` spread across `[-2.2, 2.2]`, or spectators lining both sides of the road/stadium).
     Project EVERY instance through `projectWorldToScreen(wx, 0, wz, frame)`, include all of them in the back-to-front `dist` depth sort, render a 3D contact shadow disc for each, and render `<RegistryCharacter key={{...}} entityId={{...}} x={{screenX}} y={{screenY}} scale={{perspectiveScale}} frame={{frame + idx * 13}} ... />` so every character in the crowd has a desynchronized stride/blink cycle!
   Animate `[wx, 0, wz]`, `motion`, `expr`, and `armPose` across `action_timeline` beats (`start_offset_sec * {fps}` to `end_offset_sec * {fps}`) using `interpolate` / `spring` / `lerp`.
4. **Strict Remotion + TypeScript Rules**:
   - NEVER use `useFrame` from `@react-three/fiber` (it breaks Remotion deterministic frame rendering); always drive 3D transforms and camera from `frame = useCurrentFrame()`.
   - Keep all TypeScript strictly typed (no `any`, no unused variables that break `tsc`, valid JSX).""",
        ),
        (
            "human",
            """REQUIRED_TOTAL_FRAMES: {total_frames}
FPS: {fps}
RESOLUTION: {width}x{height}
ERROR_FIX_CONTEXT: {error_context}

SHOT_GENERATION_SPEC (JSON):
{shot_spec_json}

REGISTRY (JSON):
{registry_json}

Generate `SingleShotScene.tsx`.""",
        ),
    ]
)


def slugify_id(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug[:60] or "single_shot_demo"


_ROOT_TSX_LOCK = threading.Lock()


def register_composition_in_root(
    comp_id: str,
    comp_name: str,
    import_path: str,
    export_name: str,
    duration_in_frames: int,
    fps: int,
    width: int,
    height: int,
) -> str:
    """Register or update a <Composition> in renderer/src/Root.tsx and return comp_id."""
    with _ROOT_TSX_LOCK:
        root_path = RENDERER_ROOT / "src" / "Root.tsx"
        import_line = f'import {{ {export_name} as {comp_name} }} from "{import_path}";'

        text = root_path.read_text(encoding="utf-8")
        if f'id="{comp_id}"' in text:
            text = re.sub(
                rf'(id="{re.escape(comp_id)}"\s+component=\{{{re.escape(comp_name)}\}}\s+durationInFrames=\{{)\d+(\}})',
                rf"\g<1>{duration_in_frames}\g<2>",
                text,
            )
            root_path.write_text(text, encoding="utf-8")
            return comp_id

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
            f'        fps={{{fps}}}\n'
            f'        width={{{width}}}\n'
            f'        height={{{height}}}\n'
            f'      />\n'
        )
        text = text.replace("    </>", f"{comp_block}    </>")
        root_path.write_text(text, encoding="utf-8")
        return comp_id


def register_single_shot_in_root(
    story_id: str,
    duration_in_frames: int,
    fps: int,
    width: int,
    height: int,
    shot_index: int | None = None,
) -> str:
    """Register <Composition id={comp_id}> in renderer/src/Root.tsx and return comp_id."""
    base_comp_id = story_id.replace("_", "-")
    base_comp_name = (
        "".join(part.capitalize() for part in story_id.split("_") if part)
        or "SingleShotStory"
    )
    if shot_index is None:
        return register_composition_in_root(
            comp_id=base_comp_id,
            comp_name=base_comp_name,
            import_path=f"./videos/{story_id}/SingleShotScene",
            export_name="SingleShotScene",
            duration_in_frames=duration_in_frames,
            fps=fps,
            width=width,
            height=height,
        )

    shot_tag = f"shot_{shot_index:02d}"
    return register_composition_in_root(
        comp_id=f"{base_comp_id}-shot-{shot_index:02d}",
        comp_name=f"{base_comp_name}Shot{shot_index:02d}",
        import_path=f"./videos/{story_id}/shots/{shot_tag}",
        export_name="SingleShotScene",
        duration_in_frames=duration_in_frames,
        fps=fps,
        width=width,
        height=height,
    )


def validate_renderer_typescript() -> tuple[bool, list[str]]:
    """Run TypeScript typecheck in renderer/."""
    if not (RENDERER_ROOT / "node_modules").exists():
        return True, ["Skipped tsc: renderer/node_modules not installed."]

    proc = subprocess.run(
        ["npx", "tsc", "--noEmit"],
        cwd=str(RENDERER_ROOT),
        capture_output=True,
        text=True,
    )
    if proc.returncode == 0:
        return True, []
    errors = [
        line for line in (proc.stdout + "\n" + proc.stderr).splitlines() if line.strip()
    ]
    return False, errors


def build_single_shot_tsx(
    story_id: str,
    shot_spec: ShotGenerationSpec,
    global_config: GlobalConfig,
    registry: Registry,
    shot_index: int | None = None,
) -> dict:
    """Generate shot TSX (in shots/ if shot_index is set), register in Root.tsx, and typecheck."""
    fps = global_config.project.fps
    width = global_config.project.resolution.width
    height = global_config.project.resolution.height
    total_frames = max(int(round(shot_spec.duration_sec * fps)), 30)

    story_dir = RENDERER_ROOT / "src" / "videos" / story_id
    story_dir.mkdir(parents=True, exist_ok=True)
    if not (story_dir / "Characters.tsx").exists():
        raise FileNotFoundError(
            f"Global Characters.tsx not found at {story_dir / 'Characters.tsx'}. "
            "Run generate_global_characters_tsx() before building shots."
        )

    if shot_index is None:
        tsx_path = story_dir / "SingleShotScene.tsx"
        spec_out_path = story_dir / "shot_spec.json"
        characters_import_path = "./Characters"
    else:
        shots_dir = story_dir / "shots"
        shots_dir.mkdir(parents=True, exist_ok=True)
        tsx_path = shots_dir / f"shot_{shot_index:02d}.tsx"
        spec_out_path = shots_dir / f"shot_{shot_index:02d}_spec.json"
        characters_import_path = "../Characters"

    spec_out_path.write_text(
        json.dumps(shot_spec.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    shot_spec_json = json.dumps(shot_spec.model_dump(mode="json"), indent=2)
    registry_json = json.dumps(registry.model_dump(mode="json"), indent=2)

    error_context = "None"
    ok = False
    errors: list[str] = []
    comp_id = ""

    tsx_chain = _TSX_PROMPT | get_gemini_llm(GeneratedSingleShotScene, temperature=0.3)
    for attempt in range(3):
        generated: GeneratedSingleShotScene = tsx_chain.invoke(
            {
                "shot_filename": tsx_path.name,
                "characters_import_path": characters_import_path,
                "total_frames": total_frames,
                "fps": fps,
                "width": width,
                "height": height,
                "error_context": error_context,
                "shot_spec_json": shot_spec_json,
                "registry_json": registry_json,
            }
        )
        tsx_path.write_text(
            generated.single_shot_tsx,
            encoding="utf-8",
        )
        comp_id = register_single_shot_in_root(
            story_id=story_id,
            duration_in_frames=total_frames,
            fps=fps,
            width=width,
            height=height,
            shot_index=shot_index,
        )
        ok, errors = validate_renderer_typescript()
        if ok:
            break
        relevant = [
            e for e in errors if story_id in e or tsx_path.name in e
        ]
        if not relevant:
            ok = True
            break
        error_context = (
            f"Attempt {attempt + 1} failed tsc. Fix these TypeScript errors:\n"
            + "\n".join(relevant[:15])
        )

    return {
        "story_id": story_id,
        "comp_id": comp_id,
        "story_dir": str(story_dir),
        "tsx_path": str(tsx_path),
        "total_frames": total_frames,
        "fps": fps,
        "width": width,
        "height": height,
        "validation_ok": ok,
        "validation_errors": errors if not ok else [],
    }


def _write_isolated_shot_entry(
    story_id: str,
    comp_id: str,
    total_frames: int,
    shot_index: int | None = None,
    fps: int = 30,
    width: int = 1080,
    height: int = 1920,
) -> str:
    """Create a per-shot Remotion entry file so rendering does not bundle unrelated stories."""
    story_dir = RENDERER_ROOT / "src" / "videos" / story_id
    story_dir.mkdir(parents=True, exist_ok=True)
    if shot_index is None:
        entry_path = story_dir / "_entry_single.tsx"
        import_target = "./SingleShotScene"
    else:
        entry_path = story_dir / f"_entry_shot_{shot_index:02d}.tsx"
        import_target = f"./shots/shot_{shot_index:02d}"

    entry_code = (
        'import React from "react";\n'
        'import { Composition, registerRoot } from "remotion";\n'
        f'import {{ SingleShotScene }} from "{import_target}";\n\n'
        "const IsolatedRoot: React.FC = () => (\n"
        "  <Composition\n"
        f'    id="{comp_id}"\n'
        "    component={SingleShotScene}\n"
        f"    durationInFrames={{{total_frames}}}\n"
        f"    fps={{{fps}}}\n"
        f"    width={{{width}}}\n"
        f"    height={{{height}}}\n"
        "  />\n"
        ");\n\n"
        "registerRoot(IsolatedRoot);\n"
    )
    entry_path.write_text(entry_code, encoding="utf-8")
    return entry_path.relative_to(RENDERER_ROOT).as_posix()


def render_single_shot(
    story_id: str,
    comp_id: str,
    total_frames: int,
    shot_index: int | None = None,
    shot_audio_path: str | None = None,
) -> dict:
    """Render a verification still and the single-shot MP4 (with audio if provided) via Remotion."""
    if shot_index is None:
        out_dir = RENDERER_ROOT / "out" / story_id
        still_path = out_dir / "still_mid.png"
        mp4_path = out_dir / "shot_01.mp4"
    else:
        out_dir = RENDERER_ROOT / "out" / story_id / "shots"
        still_path = out_dir / f"shot_{shot_index:02d}_still.png"
        mp4_path = out_dir / f"shot_{shot_index:02d}.mp4"
    out_dir.mkdir(parents=True, exist_ok=True)

    entry_file = _write_isolated_shot_entry(
        story_id=story_id,
        comp_id=comp_id,
        total_frames=total_frames,
        shot_index=shot_index,
    )

    mid_frame = max(1, total_frames // 2)
    subprocess.run(
        [
            "npx",
            "remotion",
            "still",
            entry_file,
            comp_id,
            str(still_path),
            "--frame",
            str(mid_frame),
            "--scale",
            "0.5",
        ],
        cwd=str(RENDERER_ROOT),
        check=True,
    )

    has_audio = bool(shot_audio_path and Path(shot_audio_path).exists())
    raw_mp4 = out_dir / f"{mp4_path.stem}_video_only.mp4" if has_audio else mp4_path

    subprocess.run(
        [
            "npx",
            "remotion",
            "render",
            entry_file,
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

    if has_audio:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(raw_mp4),
                "-i",
                str(shot_audio_path),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-shortest",
                str(mp4_path),
            ],
            check=True,
        )

    return {
        "still_path": str(still_path),
        "mp4_path": str(mp4_path),
    }


def combine_all_shots(
    story_id: str,
    approved_shots: list[dict],
    global_config: GlobalConfig,
    audio_path: str | None = None,
) -> dict:
    """Create FullVideo.tsx (<Series>) in Remotion and concatenate all shot MP4s (with audio if provided) into final_video.mp4."""
    if not approved_shots:
        raise ValueError("No approved shots to combine.")

    fps = global_config.project.fps
    width = global_config.project.resolution.width
    height = global_config.project.resolution.height

    has_audio = bool(audio_path and Path(audio_path).exists())
    if has_audio:
        public_audio = RENDERER_ROOT / "public" / story_id / "voice.wav"
        public_audio.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(audio_path, public_audio)

    story_dir = RENDERER_ROOT / "src" / "videos" / story_id
    imports: list[str] = []
    sequences: list[str] = []
    total_frames = 0

    for shot in approved_shots:
        idx = int(shot["shot_index"])
        frames = int(shot["total_frames"])
        total_frames += frames
        comp_alias = f"Shot{idx:02d}"
        imports.append(
            f'import {{ SingleShotScene as {comp_alias} }} from "./shots/shot_{idx:02d}";'
        )
        sequences.append(
            f"      <Series.Sequence durationInFrames={{{frames}}}>\n"
            f"        <{comp_alias} />\n"
            f"      </Series.Sequence>"
        )

    remotion_imports = (
        'import { Audio, Series, staticFile } from "remotion";\n'
        if has_audio
        else 'import { Series } from "remotion";\n'
    )
    audio_element = (
        f'      <Audio src={{staticFile("{story_id}/voice.wav")}} />\n'
        if has_audio
        else ""
    )

    full_video_tsx = (
        'import React from "react";\n'
        + remotion_imports
        + "\n".join(imports)
        + "\n\n"
        f"export const TOTAL_FRAMES = {total_frames};\n\n"
        "export const FullVideo: React.FC = () => {\n"
        "  return (\n"
        "    <>\n"
        + audio_element
        + "      <Series>\n"
        + "\n".join(sequences)
        + "\n      </Series>\n"
        "    </>\n"
        "  );\n"
        "};\n"
    )
    full_tsx_path = story_dir / "FullVideo.tsx"
    full_tsx_path.write_text(full_video_tsx, encoding="utf-8")

    base_comp_id = story_id.replace("_", "-")
    base_comp_name = (
        "".join(part.capitalize() for part in story_id.split("_") if part)
        or "SingleShotStory"
    )
    full_comp_id = register_composition_in_root(
        comp_id=f"{base_comp_id}-full",
        comp_name=f"{base_comp_name}Full",
        import_path=f"./videos/{story_id}/FullVideo",
        export_name="FullVideo",
        duration_in_frames=total_frames,
        fps=fps,
        width=width,
        height=height,
    )

    out_dir = RENDERER_ROOT / "out" / story_id
    out_dir.mkdir(parents=True, exist_ok=True)
    final_mp4 = out_dir / "final_video.mp4"

    mp4_paths = [Path(s["mp4_path"]) for s in approved_shots if s.get("mp4_path")]
    if mp4_paths and all(p.exists() for p in mp4_paths):
        concat_file = out_dir / "shots" / "concat_list.txt"
        concat_file.parent.mkdir(parents=True, exist_ok=True)
        concat_file.write_text(
            "\n".join(f"file '{p.resolve()}'" for p in mp4_paths) + "\n",
            encoding="utf-8",
        )
        video_only_mp4 = out_dir / "shots" / "combined_video_only.mp4"
        target_concat = video_only_mp4 if has_audio else final_mp4
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_file),
                "-c",
                "copy",
                str(target_concat),
            ],
            check=True,
        )
        if has_audio:
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(video_only_mp4),
                    "-i",
                    str(audio_path),
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-c:v",
                    "copy",
                    "-c:a",
                    "aac",
                    "-shortest",
                    str(final_mp4),
                ],
                check=True,
            )

    return {
        "full_comp_id": full_comp_id,
        "full_tsx_path": str(full_tsx_path),
        "final_mp4_path": str(final_mp4) if final_mp4.exists() else "",
        "total_frames": total_frames,
    }


def preview_in_remotion() -> str:
    """Launch Remotion Studio in renderer/ for interactive preview."""
    subprocess.run(
        ["npx", "remotion", "studio"],
        cwd=str(RENDERER_ROOT),
        check=True,
    )
    return "http://localhost:3000"
