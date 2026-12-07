from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator

class StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
    )


class AnimatedShortScript(StrictModel):
    title: str = Field(description="Short, punchy title for the animated short.")
    topic: str = Field(description="Original user topic or prompt.")
    facts: list[str] = Field(
        description="Verified, concrete real-world facts with physical cause and effect."
    )
    source: str = Field(description="Source citation for the facts (e.g. Wikipedia).")
    everyday_analogy: str = Field(
        description="Simple everyday analogy explaining the core physical/system mechanism."
    )

    hook: str = Field(description="The absurd or surprising fact in one punchy line.")
    setting: str = Field(description="Year, place, and stakes/pride.")
    action_beats: list[str] = Field(
        min_length=3,
        max_length=4,
        description="Escalation over three or four beats, each a little bigger.",
    )
    snap: str = Field(description="The exact turning point or moment it breaks.")
    deadpan_double_line: list[str] = Field(
        min_length=2,
        max_length=2,
        description="Two-line deadpan pair: ['Luckily, ...', 'Unluckily, ...'].",
    )
    explanation: str = Field(
        description="Explanation of the core idea using the everyday analogy."
    )
    consequence: str = Field(description="The rule or lasting result it created.")
    callback_twist: str = Field(description="Final ironic callback twist ending.")

    full_narration: str = Field(
        description="Complete spoken narration (~3.7 words/s, 55-70s, ~200-260 words)."
    )

class ScreenPosition(StrictModel):

    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


class BoundingBox(StrictModel):

    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def validate_bounds(self):
        if self.x + self.width > 1.001:
            raise ValueError("Bounding box exceeds horizontal frame")
        if self.y + self.height > 1.001:
            raise ValueError("Bounding box exceeds vertical frame")
        return self
    
class EntityDirection(StrictModel):
    entity_id: str = Field(
        description="Canonical ID from the registry. May appear multiple times with distinct instance_ids for crowds."
    )
    instance_id: Optional[str] = Field(
        default=None,
        description="Unique instance ID when reusing the same character model multiple times (e.g. 'spectator_1', 'spectator_2').",
    )
    crowd_count: int = Field(
        default=1,
        ge=1,
        le=100,
        description="Number of instances of this character model to render in this shot (set >1 for crowds/groups like '32 runners' or '74 soldiers').",
    )
    crowd_formation: Optional[str] = Field(
        default=None,
        description="Spatial arrangement when crowd_count > 1 (e.g. 'marathon pack along road', '4-abreast marching column', 'stadium crowd').",
    )

    screen_position: ScreenPosition
    bounding_box: Optional[BoundingBox] = None

    depth_layer: str = Field(
        description="Foreground, middle ground, or background."
    )

    facing_direction: str
    body_pose: str
    facial_expression: str
    gaze_direction: str

    primary_action: str = Field(
        description="What this entity does during the shot."
    )

    secondary_action: Optional[str] = None

    interaction_target: Optional[str] = Field(
        default=None,
        description="Entity or prop this character interacts with.",
    )

    motion_description: str = Field(
        description="Movement trajectory, direction and intensity."
    )

    visibility: str = Field(
        description="Fully visible, partially visible, off-screen, etc."
    )

    occlusion_details: Optional[str] = None


class PropDirection(StrictModel):
    prop_id: str = Field(
        description="Canonical prop ID from the registry."
    )

    screen_position: ScreenPosition
    bounding_box: Optional[BoundingBox] = None

    depth_layer: str
    orientation: str
    visual_state: str

    interaction: Optional[str] = Field(
        default=None,
        description="How the prop is being used or manipulated.",
    )

    movement: Optional[str] = None

    continuity_requirement: Optional[str] = Field(
        default=None,
        description="Details that must remain consistent.",
    )


class ActionBeat(StrictModel):
    beat_id: str

    start_offset_sec: float = Field(ge=0)
    end_offset_sec: float = Field(gt=0)

    entity_ids: list[str] = Field(default_factory=list)

    action: str = Field(
        description="The action occurring during this beat."
    )

    movement_details: str
    interaction_details: Optional[str] = None

    visual_change: Optional[str] = Field(
        default=None,
        description="What visibly changes by the end of this beat.",
    )

    @model_validator(mode="after")
    def validate_beat(self):
        if self.end_offset_sec <= self.start_offset_sec:
            raise ValueError("Invalid action beat timing")
        return self


class CameraDirection(StrictModel):
    angle: str
    shot_scale: str
    framing: str

    camera_position: str
    viewing_direction: str

    lens_description: Optional[str] = None
    depth_of_field: Optional[str] = None

    movement_type: str = Field(
        description="Locked, pan, tilt, dolly, tracking, zoom, etc."
    )

    movement_direction: Optional[str] = None
    movement_intensity: Optional[str] = None

    focus_subject: str
    composition: str = Field(
        description="Subject placement, negative space, symmetry, visual balance."
    )

    headroom: Optional[str] = None
    lookroom: Optional[str] = None


class LightingDirection(StrictModel):
    lighting_type: str
    key_light_direction: str
    fill_light: Optional[str] = None
    back_light: Optional[str] = None

    light_quality: str
    intensity: str
    color_temperature: str

    shadow_description: str
    ambient_lighting: str
    lighting_mood: str

class EnvironmentDirection(StrictModel):
    location_id: str

    setting_description: str
    background_elements: list[str] = Field(default_factory=list)
    foreground_elements: list[str] = Field(default_factory=list)

    architectural_layout: str
    environment_state: str

    atmosphere: Optional[str] = None
    environmental_motion: list[str] = Field(default_factory=list)


class VisualDirection(StrictModel):
    art_style: str
    rendering_style: str

    geometry_style: str
    texture_quality: str

    color_palette: list[str] = Field(default_factory=list)
    dominant_colors: list[str] = Field(default_factory=list)

    visual_mood: str
    realism_level: str

    consistency_instructions: list[str] = Field(
        default_factory=list
    )


class OverlayDirection(StrictModel):
    element_type: str = Field(
        description="Caption, subtitle, arrow, emoji, watermark, graphic, etc."
    )

    content: str
    screen_position: ScreenPosition

    start_offset_sec: float = Field(ge=0)
    end_offset_sec: float = Field(gt=0)

    font_style: Optional[str] = None
    font_color: Optional[str] = None
    outline_or_shadow: Optional[str] = None

    animation: Optional[str] = None
    anchor_entity_id: Optional[str] = None


class ContinuityDirection(StrictModel):
    previous_shot_reference: Optional[str] = None

    opening_state: str = Field(
        description="Exact visual state at the beginning of this shot."
    )

    closing_state: str = Field(
        description="Exact visual state at the end of this shot."
    )

    character_continuity: list[str] = Field(default_factory=list)
    prop_continuity: list[str] = Field(default_factory=list)
    environment_continuity: list[str] = Field(default_factory=list)

    carry_forward_details: list[str] = Field(
        default_factory=list,
        description="Details that the next shot must preserve.",
    )


class NarrativeDirection(StrictModel):
    story_beat: str
    narrative_purpose: str

    narration_segment: Optional[str] = None
    dialogue: list[str] = Field(default_factory=list)

    emotional_intent: str
    viewer_takeaway: Optional[str] = None

    narration_visual_alignment: str = Field(
        description="How the visuals reinforce the narration."
    )


class ShotGenerationSpec(StrictModel):
    # Identification
    shot_id: str
    scene_id: str

    # Timing
    duration_sec: float = Field(gt=0)

    # Narrative
    narrative: NarrativeDirection

    # Main visual composition
    layout_type: str
    overall_visual_description: str

    # Scene and entities
    environment: EnvironmentDirection
    entities: list[EntityDirection] = Field(default_factory=list)
    props: list[PropDirection] = Field(default_factory=list)

    # Temporal action
    action_timeline: list[ActionBeat] = Field(default_factory=list)

    # Production direction
    camera: CameraDirection
    lighting: LightingDirection
    visual_style: VisualDirection

    # Editorial direction
    overlays: list[OverlayDirection] = Field(default_factory=list)

    # Continuity
    continuity: ContinuityDirection

    # Generator-facing instructions
    generation_prompt: str = Field(
        description="Complete visual prompt for the video generation model."
    )

    negative_prompt: list[str] = Field(default_factory=list)

    technical_constraints: list[str] = Field(
        default_factory=list
    )

    @model_validator(mode="after")
    def validate_shot(self):
        # Validate timeline fits within this single shot.
        for beat in self.action_timeline:
            if beat.end_offset_sec > self.duration_sec + 0.001:
                raise ValueError(
                    f"Action beat {beat.beat_id} exceeds shot duration"
                )

        for overlay in self.overlays:
            if overlay.end_offset_sec <= overlay.start_offset_sec:
                raise ValueError("Invalid overlay timing")

            if overlay.end_offset_sec > self.duration_sec + 0.001:
                raise ValueError("Overlay exceeds shot duration")

        instance_ids = [
            entity.instance_id
            for entity in self.entities
            if entity.instance_id is not None
        ]
        if len(instance_ids) != len(set(instance_ids)):
            raise ValueError("Duplicate instance_id values in shot")

        return self

class GeneratedCharactersFile(StrictModel):
    character_ids: list[str] = Field(
        description="Canonical character entity_ids implemented in Characters.tsx."
    )
    characters_tsx: str = Field(
        description="Complete valid TypeScript React file Characters.tsx exporting INK, PALETTES, lerp, CharacterProps, CHARACTER_COMPONENTS, and RegistryCharacter."
    )


class GeneratedSingleShotScene(StrictModel):
    total_frames: int = Field(gt=0)
    fps: int = Field(gt=0)
    single_shot_tsx: str = Field(
        description="Complete valid TypeScript React file SingleShotScene.tsx exporting TOTAL_FRAMES and SingleShotScene."
    )
