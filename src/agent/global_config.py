from langchain_core.prompts import ChatPromptTemplate
from agent.llm import get_gemini_llm
from typing import Literal
from pydantic import BaseModel
import yaml
from pathlib import Path
from enum import Enum
from typing import Optional, Literal
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)
import re

class StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        use_enum_values=True,
    )

class AspectRatio(str, Enum):
    PORTRAIT = "9:16"
    LANDSCAPE = "16:9"
    SQUARE = "1:1"
    SOCIAL_PORTRAIT = "4:5"
    CUSTOM = "custom"


class RealismLevel(str, Enum):
    STYLIZED = "stylized"
    SEMI_REALISTIC = "semi_realistic"
    REALISTIC = "realistic"
    PHOTOREALISTIC = "photorealistic"


class CameraMovement(str, Enum):
    STATIC = "static"
    PAN = "pan"
    TILT = "tilt"
    DOLLY = "dolly"
    TRACKING = "tracking"
    ZOOM = "zoom"
    CRANE = "crane"
    HANDHELD = "handheld"
    ORBIT = "orbit"


class CameraAngle(str, Enum):
    EYE_LEVEL = "eye_level"
    HIGH_ANGLE = "high_angle"
    LOW_ANGLE = "low_angle"
    BIRDS_EYE = "birds_eye"
    WORMS_EYE = "worms_eye"
    DUTCH_ANGLE = "dutch_angle"


class Framing(str, Enum):
    EXTREME_WIDE = "extreme_wide"
    WIDE = "wide"
    MEDIUM_WIDE = "medium_wide"
    MEDIUM = "medium"
    MEDIUM_CLOSEUP = "medium_closeup"
    CLOSEUP = "closeup"
    EXTREME_CLOSEUP = "extreme_closeup"
    POV = "pov"


class LightingStyle(str, Enum):
    NATURAL = "natural"
    CINEMATIC = "cinematic"
    HIGH_KEY = "high_key"
    LOW_KEY = "low_key"
    SOFT = "soft"
    DRAMATIC = "dramatic"
    STYLIZED = "stylized"


class Pacing(str, Enum):
    SLOW = "slow"
    MODERATE = "moderate"
    FAST = "fast"
    DYNAMIC = "dynamic"


class Transition(str, Enum):
    HARD_CUT = "hard_cut"
    DISSOLVE = "dissolve"
    FADE_IN = "fade_in"
    FADE_OUT = "fade_out"
    WIPE = "wipe"
    MATCH_CUT = "match_cut"
    J_CUT = "j_cut"
    L_CUT = "l_cut"


class Resolution(StrictModel):
    width: int = Field(ge=256, le=7680)
    height: int = Field(ge=256, le=7680)


class ProjectSettings(StrictModel):
    title: str
    description: Optional[str] = None

    target_duration_seconds: float = Field(
        default=60,
        gt=0,
        le=3600,
    )

    aspect_ratio: AspectRatio = AspectRatio.PORTRAIT

    resolution: Resolution = Field(
        default_factory=lambda: Resolution(
            width=1080,
            height=1920,
        )
    )

    fps: Literal[24, 25, 30, 48, 50, 60] = 30

    @model_validator(mode="after")
    def validate_aspect_ratio(self):
        if self.aspect_ratio == AspectRatio.CUSTOM:
            return self

        ratio_map = {
            AspectRatio.PORTRAIT: 9 / 16,
            AspectRatio.LANDSCAPE: 16 / 9,
            AspectRatio.SQUARE: 1,
            AspectRatio.SOCIAL_PORTRAIT: 4 / 5,
        }

        expected = ratio_map[self.aspect_ratio]
        actual = self.resolution.width / self.resolution.height

        if abs(actual - expected) > 0.02:
            raise ValueError(
                f"Resolution does not match {self.aspect_ratio}"
            )

        return self


class ColorSpec(StrictModel):
    name: str
    hex: str
    purpose: Optional[str] = None

    @field_validator("hex")
    @classmethod
    def validate_hex(cls, value):
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            raise ValueError("Color must be a valid #RRGGBB hex")
        return value.upper()


class ColorSystem(StrictModel):
    primary: list[ColorSpec] = Field(default_factory=list)
    secondary: list[ColorSpec] = Field(default_factory=list)
    accent: list[ColorSpec] = Field(default_factory=list)

    color_grading: Optional[str] = None
    saturation: Optional[Literal[
        "muted", "natural", "vibrant", "highly_saturated"
    ]] = None


class VisualIdentity(StrictModel):
    art_style: str
    rendering_style: str

    realism: RealismLevel = RealismLevel.STYLIZED

    texture_style: Optional[str] = None
    geometry_style: Optional[str] = None

    visual_references: list[str] = Field(default_factory=list)

    color_system: ColorSystem = Field(
        default_factory=ColorSystem
    )

    visual_rules: list[str] = Field(default_factory=list)

class CameraConfig(StrictModel):
    default_framing: Framing = Framing.MEDIUM

    default_angle: CameraAngle = CameraAngle.EYE_LEVEL

    default_movement: CameraMovement = CameraMovement.STATIC

    allowed_movements: list[CameraMovement] = Field(
        default_factory=lambda: [
            CameraMovement.STATIC,
            CameraMovement.PAN,
            CameraMovement.DOLLY,
            CameraMovement.TRACKING,
        ]
    )

    lens_style: Optional[str] = None
    depth_of_field: Optional[str] = None

    composition_rules: list[str] = Field(
        default_factory=list
    )

    camera_consistency: bool = True

class LightingConfig(StrictModel):
    style: LightingStyle = LightingStyle.CINEMATIC

    shadow_style: Optional[str] = None

    contrast: Optional[Literal[
        "low", "medium", "high"
    ]] = None

    color_temperature_kelvin: Optional[int] = Field(
        default=None,
        ge=1000,
        le=12000,
    )

    key_light_description: Optional[str] = None
    fill_light_description: Optional[str] = None
    rim_light_description: Optional[str] = None

    atmosphere: Optional[str] = None

    lighting_rules: list[str] = Field(
        default_factory=list
    )

class EnvironmentConfig(StrictModel):
    world_description: Optional[str] = None

    architectural_style: Optional[str] = None

    environment_style: Optional[str] = None

    default_time_of_day: Optional[str] = None

    weather: Optional[str] = None

    atmosphere: Optional[str] = None

    environment_rules: list[str] = Field(
        default_factory=list
    )

    spatial_consistency: bool = True


class CharacterRules(StrictModel):
    identity_consistency: bool = True

    appearance_consistency: bool = True

    clothing_consistency: bool = True

    anatomy_consistency: bool = True

    expressions_allowed: bool = True

    character_rules: list[str] = Field(
        default_factory=list
    )


class MaterialConfig(StrictModel):
    material_style: Optional[str] = None

    texture_quality: Optional[str] = None

    reflections: Optional[str] = None

    surface_detail: Optional[str] = None

    materials_rules: list[str] = Field(
        default_factory=list
    )


class AudioConfig(StrictModel):
    narration_enabled: bool = True

    narration_language: Optional[str] = None

    narration_style: Optional[str] = None

    narration_voice_description: Optional[str] = None

    narration_pace: Optional[str] = None

    background_music_enabled: bool = True

    music_style: Optional[str] = None

    music_mood: Optional[str] = None

    sound_effects_enabled: bool = True

    ambience_enabled: bool = True

    audio_rules: list[str] = Field(
        default_factory=list
    )



class EditingConfig(StrictModel):
    pacing: Pacing = Pacing.MODERATE

    allowed_transitions: list[Transition] = Field(
        default_factory=lambda: [
            Transition.HARD_CUT,
            Transition.DISSOLVE,
        ]
    )

    preferred_transition: Transition = Transition.HARD_CUT

    average_shot_duration_seconds: Optional[float] = Field(
        default=None,
        gt=0,
    )

    synchronization: list[str] = Field(
        default_factory=list
    )

    editing_rules: list[str] = Field(
        default_factory=list
    )


class TextOverlayConfig(StrictModel):
    captions_enabled: bool = True

    subtitle_style: Optional[str] = None

    font_style: Optional[str] = None

    text_animation: Optional[str] = None

    caption_position: Optional[str] = None

    maximum_words_per_overlay: Optional[int] = Field(
        default=None,
        ge=1,
        le=30,
    )

    graphics_rules: list[str] = Field(
        default_factory=list
    )


class ContinuityConfig(StrictModel):
    character_identity_locked: bool = True

    environment_layout_locked: bool = True

    prop_identity_locked: bool = True

    costume_continuity: bool = True

    lighting_continuity: bool = True

    time_continuity: bool = True

    track_character_positions: bool = True

    track_object_states: bool = True

    continuity_rules: list[str] = Field(
        default_factory=list
    )


class GenerationConstraints(StrictModel):
    required_elements: list[str] = Field(
        default_factory=list
    )

    forbidden_elements: list[str] = Field(
        default_factory=list
    )

    negative_prompt: Optional[str] = None

    additional_constraints: list[str] = Field(
        default_factory=list
    )


class FieldProvenance(StrictModel):
    field_path: str

    source: Literal[
        "user_input",
        "reference_video",
        "script",
        "ai_inference",
    ]

    status: Literal[
        "locked",
        "proposed",
        "human_approved",
        "uncertain",
    ]

    confidence: Optional[float] = Field(
        default=None,
        ge=0,
        le=1,
    )



class GlobalConfig(StrictModel):
    schema_version: str = "1.0"

    project: ProjectSettings

    visual_identity: VisualIdentity

    camera: CameraConfig = Field(
        default_factory=CameraConfig
    )

    lighting: LightingConfig = Field(
        default_factory=LightingConfig
    )

    environment: EnvironmentConfig = Field(
        default_factory=EnvironmentConfig
    )

    character_rules: CharacterRules = Field(
        default_factory=CharacterRules
    )

    materials: MaterialConfig = Field(
        default_factory=MaterialConfig
    )

    audio: AudioConfig = Field(
        default_factory=AudioConfig
    )

    editing: EditingConfig = Field(
        default_factory=EditingConfig
    )

    text_overlays: TextOverlayConfig = Field(
        default_factory=TextOverlayConfig
    )

    continuity: ContinuityConfig = Field(
        default_factory=ContinuityConfig
    )

    generation_constraints: GenerationConstraints = Field(
        default_factory=GenerationConstraints
    )

    provenance: list[FieldProvenance] = Field(
        default_factory=list
    )

    locked_fields: list[str] = Field(
        default_factory=list
    )

    assumptions: list[str] = Field(
        default_factory=list
    )

    approval_status: Literal[
        "draft",
        "pending_review",
        "approved",
    ] = "draft"

prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """
            You are a professional video production
            configuration designer.

            Generate a GlobalConfig using the user's
            requirements and approved video script.

            Do not invent user preferences.

            Distinguish explicitly supplied requirements
            from AI-inferred creative decisions.

            Ensure all global rules are reusable across
            individual shots.

            LIGHTING GUIDELINE:
            Prefer bright, high-key, well-lit environments with
            luminous color palettes, lifted shadows, and high
            readability. Avoid dark, muddy, or underexposed
            lighting defaults.
            """
        ),
        (
            "human",
            """
            APPROVED SCRIPT:
            {script}
            """
        )
    ]
)


def generate_config(script: str, output_path: Path | str = Path("global.conf")) -> GlobalConfig:
    config_chain = prompt | get_gemini_llm(GlobalConfig, temperature=0.2)
    global_config = config_chain.invoke({
        "script": script
    })
    config_path = Path(output_path)
    config_path.parent.mkdir(parents=True, exist_ok=True)

    config_path.write_text(
        yaml.safe_dump(
            global_config.model_dump(mode="json"),
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    return global_config
