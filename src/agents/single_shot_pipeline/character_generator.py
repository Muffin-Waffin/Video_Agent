import json
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.prompts import ChatPromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
from langchain_openai import ChatOpenAI

from agents.single_shot_pipeline.models import GeneratedCharactersFile
from agents.single_shot_pipeline.shot_renderer import (
    RENDERER_ROOT,
    validate_renderer_typescript,
)
from agents.video_generation.global_config import GlobalConfig
from agents.video_generation.registry import Registry

load_dotenv()

_primary_llm = ChatOpenAI(
    model="DeepSeek-V4-Flash",
    temperature=0.3,
    max_retries=4,
    base_url= "https://api.tokenlab.amd.com/v1"
)
_fallback_llm_2 = ChatGroq(
    model="openai/gpt-oss-120b",
    temperature=0.3,
    max_tokens=16384,
)

_fallback_llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
    temperature=0.3,
    max_retries=4,
)

_characters_llm = _primary_llm.with_fallbacks([_fallback_llm, _fallback_llm_2]).with_structured_output(
    GeneratedCharactersFile
)

_CHARACTERS_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """You are an expert Remotion + React + SVG Character Designer.
Generate a global, reusable `Characters.tsx` file for an animated short story.
Every character in `REGISTRY.characters` MUST have a bespoke, expressive SVG component that captures their exact appearance (hair, face, skin, body type, clothing items, colors, accessories, and signature features) from `REGISTRY` and matches `GLOBAL_CONFIG.visual_identity` and `GLOBAL_CONFIG.character_rules`.

EXACT EXPORTS REQUIRED IN `Characters.tsx`:
1. `import React from "react";`
   `import {{ interpolate }} from "remotion";`
2. `export const INK = "<ink hex from visual_identity or #241726>";`
3. `export const PALETTES: Record<"day" | "golden" | "night_neon" | "studio", {{ top: string; bottom: string; ground: string }}> = {{ ... }};` (incorporate `GLOBAL_CONFIG.visual_identity.color_system` where appropriate).
4. `export const lerp = (a: number, b: number, t: number) => interpolate(Math.max(0, Math.min(1, t)), [0, 1], [a, b]);`
5. `export interface CharacterProps`:
   ```ts
   export interface CharacterProps {{
     x: number;
     y?: number;
     scale?: number;
     facing?: 1 | -1;
     expr?: "neutral" | "shock" | "smug" | "angry" | "happy" | "exhausted";
     motion?: "idle" | "walk" | "jump" | "recoil" | "stumble";
     armPose?: "swing" | "reach" | "hold" | "raise";
     frame: number;
     progress?: number;
     children?: React.ReactNode;
   }}
   ```
6. A dedicated React.FC<CharacterProps> component for EVERY `entity_id` in `REGISTRY.characters` (drawing custom SVG head, hair, facial expressions, blinking, limbs with walk/stumble/jump/recoil/idle animation, outfit, and accessories, plus rendering `children` in the front hand). Always guard `const safeFrame = Number.isFinite(frame) ? frame : 0;` so transforms can never produce `NaN`.
   - GROUND ANCHOR AT `(0, 0)`: Every character MUST be drawn with their feet/soles resting at local `y = 0` and extending UPWARD into negative `y` (legs `-60..0`, torso `-145..-55`, head around `-205`, total height ~260px), with a subtle contact shadow ellipse at `(0, 0)`. That way `(x, y)` is always the exact ground-contact point.
   - MULTI-INSTANCE / CROWD SAFE: Each character component may be rendered multiple times simultaneously in a crowd! Never hardcode static SVG `<defs>` IDs (like `id="grad1"` or `clipPath`) inside a character component — use flat fills/strokes or `React.useId()` so multiple instances never collide.
7. `export const CHARACTER_COMPONENTS: Record<string, React.FC<CharacterProps>> = {{ ... }};` mapping every canonical `entity_id` from `REGISTRY.characters` to its component.
8. `export const RegistryCharacter: React.FC<CharacterProps & {{ entityId: string }}>` which looks up `CHARACTER_COMPONENTS[entityId]` (falling back to the first character or a simple default SVG character if an unknown `entityId` is passed) and renders it.

TYPESCRIPT RULES:
- Strict TypeScript, zero `any` types, valid JSX, no unused imports.""",
        ),
        (
            "human",
            """CHARACTER_IDS: {character_ids}
ERROR_FIX_CONTEXT: {error_context}

GLOBAL_CONFIG (JSON):
{global_config_json}

REGISTRY_CHARACTERS (JSON):
{characters_json}

Generate `Characters.tsx`.""",
        ),
    ]
)

_characters_chain = _CHARACTERS_PROMPT | _characters_llm


def generate_global_characters_tsx(
    story_id: str,
    global_config: GlobalConfig,
    registry: Registry,
) -> dict:
    """Generate a global Characters.tsx file for the story from Registry + GlobalConfig."""
    story_dir = RENDERER_ROOT / "src" / "videos" / story_id
    story_dir.mkdir(parents=True, exist_ok=True)
    characters_path = story_dir / "Characters.tsx"

    character_ids = list(registry.characters.keys())
    global_config_json = json.dumps(global_config.model_dump(mode="json"), indent=2)
    characters_json = json.dumps(
        {cid: char.model_dump(mode="json") for cid, char in registry.characters.items()},
        indent=2,
    )

    error_context = "None"
    ok = False
    errors: list[str] = []

    for attempt in range(3):
        generated: GeneratedCharactersFile = _characters_chain.invoke(
            {
                "character_ids": character_ids,
                "error_context": error_context,
                "global_config_json": global_config_json,
                "characters_json": characters_json,
            }
        )
        characters_path.write_text(generated.characters_tsx, encoding="utf-8")

        ok, errors = validate_renderer_typescript()
        relevant = [e for e in errors if story_id in e or "Characters.tsx" in e]
        if ok or not relevant:
            ok = True
            break
        error_context = (
            f"Attempt {attempt + 1} failed tsc. Fix these TypeScript errors in Characters.tsx:\n"
            + "\n".join(relevant[:15])
        )

    return {
        "characters_tsx_path": str(characters_path),
        "character_ids": character_ids,
        "characters_tsc_ok": ok,
        "characters_tsc_errors": errors if not ok else [],
    }
