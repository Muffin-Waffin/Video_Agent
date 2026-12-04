from __future__ import annotations

import json
from pathlib import Path
from dotenv import load_dotenv
from langchain_core.prompts import ChatPromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
from langchain_openai import ChatOpenAI

from agents.single_shot_pipeline.models import (
    AnimatedShortScript,
    ShotGenerationSpec,
)
from agents.video_generation.global_config import GlobalConfig
from agents.video_generation.registry import Registry

load_dotenv()

_primary_llm = ChatOpenAI(
    model="DeepSeek-V4-Flash",
    temperature=0.3,
    max_retries=4,
    base_url="https://api.tokenlab.amd.com/v1",
)
_fallback_llm_2 = ChatGroq(
    model="openai/gpt-oss-120b",
    temperature=0.4,
    max_tokens=12000,
)

_fallback_llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
    temperature=0.4,
    max_retries=4,
)

_shot_spec_llm = _primary_llm.with_fallbacks([_fallback_llm, _fallback_llm_2]).with_structured_output(
    ShotGenerationSpec
)

_SHOT_SPEC_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """You are a Lead Shot Director for animated short-form video production.
Your task is to generate ONE single, complete, production-ready ShotGenerationSpec for shot #{shot_index} (`{target_beat}`) of the script.

STRICT RULES:
1. Use ONLY canonical IDs from the provided REGISTRY:
   - `environment.location_id` must match one of the location IDs in REGISTRY.locations (or a clear canonical location ID if locations is empty).
   - Every `entities[i].entity_id` must match a key in REGISTRY.characters.
   - Every `props[i].prop_id` must match a key in REGISTRY.props.
   - Every `action_timeline[i].entity_ids` entry must reference valid entity/prop IDs present in this shot.
2. Respect GLOBAL_CONFIG:
   - Match visual_identity, color_system, camera defaults, lighting, and realism rules.
   - Respect `project.aspect_ratio` (e.g. 9:16 vertical framing) and `project.fps`.
3. Timing & Validation:
   - If `TARGET_AUDIO_DURATION_SEC` is provided (> 0), set `duration_sec` to match `TARGET_AUDIO_DURATION_SEC` closely (within 0.2s) and align `action_timeline` beats to `BEAT_WORD_TIMINGS` so reactions land on key spoken words. Otherwise choose a realistic `duration_sec` between 4.0 and 7.0 seconds.
   - Every `ActionBeat` in `action_timeline` must have `0 <= start_offset_sec < end_offset_sec <= duration_sec`.
   - Keep `overlays` empty (`[]`) if captions/labels are disabled in GLOBAL_CONFIG or script rules; otherwise ensure `0 <= start_offset_sec < end_offset_sec <= duration_sec`.
   - CROWD & GROUP HEADCOUNTS: Whenever the narration or visual beat mentions a group or specific number of people (e.g., "32 runners", "74 soldiers", "a crowd of spectators"), you MUST match that visual scale by setting `crowd_count` (e.g. `crowd_count=30` or `32`, up to 100) and `crowd_formation` (e.g. `"marathon pack stretching down the dusty road"`) on an appropriate canonical `entity_id`, rather than only showing 1 or 2 people! You may also combine named hero entities (`crowd_count=1`) with a background/midground pack (`crowd_count=30`).
4. Spatial coordinates:
   - Normalized `ScreenPosition` (0..1, top-left origin) and valid `BoundingBox` (`x + width <= 1`, `y + height <= 1`).
5. Continuity & Feedback:
   - If `PREVIOUS_SHOT_CONTINUITY` is provided, preserve `carry_forward_details` and transition cleanly from its `closing_state` into this shot's `opening_state`.
   - If `REVISION_FEEDBACK` is provided, incorporate every requested change.
6. Make `generation_prompt` vivid, specific, and self-contained for rendering a single shot.""",
        ),
        (
            "human",
            """SHOT NUMBER: {shot_index}
TARGET BEAT: {target_beat}
BEAT NARRATION SEGMENT: {beat_narration}
TARGET_AUDIO_DURATION_SEC: {target_duration_sec}
BEAT_WORD_TIMINGS: {beat_word_timings}

SCRIPT TITLE: {title}
FULL NARRATION:
{full_narration}

PREVIOUS_SHOT_CONTINUITY:
{previous_continuity}

REVISION_FEEDBACK:
{revision_feedback}

GLOBAL_CONFIG (JSON):
{global_config_json}

REGISTRY (JSON):
{registry_json}

AVAILABLE REGISTRY IDS:
- Characters: {character_ids}
- Locations: {location_ids}
- Props: {prop_ids}

Generate the single ShotGenerationSpec.""",
        ),
    ]
)

_shot_spec_chain = _SHOT_SPEC_PROMPT | _shot_spec_llm


def extract_shot_beats(script: AnimatedShortScript) -> list[dict[str, str]]:
    """Build ordered beat list from an AnimatedShortScript."""
    beats: list[dict[str, str]] = [
        {"beat_name": "hook", "narration": script.hook},
        {"beat_name": "setting", "narration": script.setting},
    ]
    for idx, action in enumerate(script.action_beats, start=1):
        beats.append({"beat_name": f"action_{idx}", "narration": action})
    beats.append({"beat_name": "snap", "narration": script.snap})
    beats.append(
        {
            "beat_name": "deadpan",
            "narration": " ".join(script.deadpan_double_line),
        }
    )
    beats.append({"beat_name": "explanation", "narration": script.explanation})
    beats.append({"beat_name": "consequence", "narration": script.consequence})
    beats.append({"beat_name": "callback", "narration": script.callback_twist})
    return beats


def generate_single_shot_spec(
    script: AnimatedShortScript,
    global_config: GlobalConfig,
    registry: Registry,
    target_beat: str = "hook",
    output_dir: Path | None = None,
    shot_index: int = 1,
    beat_narration: str = "",
    previous_shot_spec: ShotGenerationSpec | None = None,
    revision_feedback: str | None = None,
    spec_path: Path | None = None,
    target_duration_sec: float | None = None,
    beat_word_timings: list[dict] | None = None,
) -> ShotGenerationSpec:
    """Generate a single ShotGenerationSpec grounded in script, GlobalConfig, and Registry."""
    prev_continuity = "None (opening shot)"
    if previous_shot_spec is not None:
        prev_continuity = json.dumps(
            {
                "previous_shot_id": previous_shot_spec.shot_id,
                "closing_state": previous_shot_spec.continuity.closing_state,
                "carry_forward_details": previous_shot_spec.continuity.carry_forward_details,
                "character_continuity": previous_shot_spec.continuity.character_continuity,
                "prop_continuity": previous_shot_spec.continuity.prop_continuity,
            },
            indent=2,
        )

    spec: ShotGenerationSpec = _shot_spec_chain.invoke(
        {
            "shot_index": shot_index,
            "target_beat": target_beat,
            "beat_narration": beat_narration or script.hook,
            "target_duration_sec": f"{target_duration_sec:.2f}" if target_duration_sec else "Not specified (4.0-7.0s)",
            "beat_word_timings": json.dumps(beat_word_timings or [], ensure_ascii=False),
            "title": script.title,
            "full_narration": script.full_narration,
            "previous_continuity": prev_continuity,
            "revision_feedback": revision_feedback or "None",
            "global_config_json": json.dumps(
                global_config.model_dump(mode="json"), indent=2
            ),
            "registry_json": json.dumps(
                registry.model_dump(mode="json"), indent=2
            ),
            "character_ids": list(registry.characters.keys()),
            "location_ids": list(registry.locations.keys()),
            "prop_ids": list(registry.props.keys()),
        }
    )

    target_file = spec_path
    if target_file is None and output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        target_file = output_dir / "shot_spec.json"

    if target_file is not None:
        target_file.parent.mkdir(parents=True, exist_ok=True)
        target_file.write_text(
            json.dumps(spec.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    return spec
