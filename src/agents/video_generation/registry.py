from langchain_google_genai import ChatGoogleGenerativeAI
from enum import Enum
from typing import Optional, Literal
import json
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)
from pathlib import Path
from langchain_core.prompts import ChatPromptTemplate

# ============================================================
# BASE
# ============================================================

class StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        use_enum_values=True,
    )


# ============================================================
# ENUMS
# ============================================================

class EntityType(str, Enum):
    CHARACTER = "character"
    LOCATION = "location"
    PROP = "prop"


class AssetType(str, Enum):
    IMAGE = "image"
    VIDEO = "video"
    MODEL_3D = "model_3d"
    TEXTURE = "texture"
    AUDIO = "audio"
    OTHER = "other"


class GenderPresentation(str, Enum):
    MASCULINE = "masculine"
    FEMININE = "feminine"
    ANDROGYNOUS = "androgynous"
    UNSPECIFIED = "unspecified"


class PropCategory(str, Enum):
    FURNITURE = "furniture"
    ELECTRONIC = "electronic"
    TOOL = "tool"
    DECORATION = "decoration"
    VEHICLE = "vehicle"
    CLOTHING = "clothing"
    WEAPON = "weapon"
    CONSUMABLE = "consumable"
    ARCHITECTURE = "architecture"
    OTHER = "other"


class MaterialType(str, Enum):
    WOOD = "wood"
    METAL = "metal"
    PLASTIC = "plastic"
    GLASS = "glass"
    FABRIC = "fabric"
    STONE = "stone"
    CONCRETE = "concrete"
    SKIN = "skin"
    PAPER = "paper"
    OTHER = "other"


# ============================================================
# SHARED MODELS
# ============================================================

class ColorSpec(StrictModel):
    name: str
    hex: Optional[str] = None


class Vector3(StrictModel):
    x: float
    y: float
    z: float


class Rotation3(StrictModel):
    x: float = 0
    y: float = 0
    z: float = 0


class BoundingBox(StrictModel):
    """
    Normalized 2D coordinates.
    Values range from 0 to 1.
    Origin is top-left.
    """

    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def validate_bounds(self):
        if self.x + self.width > 1:
            raise ValueError("Bounding box exceeds image width")

        if self.y + self.height > 1:
            raise ValueError("Bounding box exceeds image height")

        return self


class AssetReference(StrictModel):
    asset_id: str
    asset_type: AssetType

    uri: Optional[str] = None
    description: Optional[str] = None

    is_primary_reference: bool = False


class EntityBase(StrictModel):
    entity_id: str

    name: str

    description: str

    aliases: list[str] = Field(default_factory=list)

    tags: list[str] = Field(default_factory=list)

    visual_references: list[AssetReference] = Field(
        default_factory=list
    )

    identity_locked: bool = True

    notes: Optional[str] = None


# ============================================================
# CHARACTER APPEARANCE
# ============================================================

class HairAppearance(StrictModel):
    color: Optional[ColorSpec] = None

    style: Optional[str] = None

    length: Optional[str] = None

    texture: Optional[str] = None


class FaceAppearance(StrictModel):
    face_shape: Optional[str] = None

    eye_color: Optional[ColorSpec] = None

    eye_shape: Optional[str] = None

    nose_description: Optional[str] = None

    facial_features: list[str] = Field(
        default_factory=list
    )


class BodyAppearance(StrictModel):
    body_type: Optional[str] = None

    height_description: Optional[str] = None

    proportions: Optional[str] = None

    posture: Optional[str] = None


class ClothingItem(StrictModel):
    item_id: str

    name: str

    description: str

    colors: list[ColorSpec] = Field(
        default_factory=list
    )

    material: Optional[str] = None

    layering_order: Optional[int] = None


class CharacterAppearance(StrictModel):
    age_appearance: Optional[str] = None

    gender_presentation: GenderPresentation = (
        GenderPresentation.UNSPECIFIED
    )

    skin_tone: Optional[ColorSpec] = None

    hair: HairAppearance = Field(
        default_factory=HairAppearance
    )

    face: FaceAppearance = Field(
        default_factory=FaceAppearance
    )

    body: BodyAppearance = Field(
        default_factory=BodyAppearance
    )

    clothing: list[ClothingItem] = Field(
        default_factory=list
    )

    accessories: list[str] = Field(
        default_factory=list
    )

    signature_features: list[str] = Field(
        default_factory=list
    )


class CharacterEntity(EntityBase):
    entity_type: Literal["character"] = "character"

    appearance: CharacterAppearance

    default_expression: Optional[str] = None

    default_posture: Optional[str] = None

    voice_description: Optional[str] = None

    movement_style: Optional[str] = None

    animation_style: Optional[str] = None

    character_rules: list[str] = Field(
        default_factory=list
    )


# ============================================================
# LOCATION / ENVIRONMENT
# ============================================================

class SpatialAnchor(StrictModel):
    """
    A fixed landmark within a location.
    Coordinates are normalized to the location's
    chosen 2D reference layout.
    """

    anchor_id: str

    name: str

    description: str

    position: BoundingBox

    connected_entities: list[str] = Field(
        default_factory=list
    )


class EnvironmentLighting(StrictModel):
    lighting_type: Optional[str] = None

    dominant_colors: list[ColorSpec] = Field(
        default_factory=list
    )

    light_sources: list[str] = Field(
        default_factory=list
    )

    atmosphere: Optional[str] = None


class LocationEntity(EntityBase):
    entity_type: Literal["location"] = "location"

    environment_type: Optional[str] = None

    architectural_style: Optional[str] = None

    dimensions_description: Optional[str] = None

    layout_description: Optional[str] = None

    spatial_anchors: list[SpatialAnchor] = Field(
        default_factory=list
    )

    default_lighting: EnvironmentLighting = Field(
        default_factory=EnvironmentLighting
    )

    default_time_of_day: Optional[str] = None

    weather: Optional[str] = None

    permanent_features: list[str] = Field(
        default_factory=list
    )

    contained_entities: list[str] = Field(
        default_factory=list
    )

    environment_rules: list[str] = Field(
        default_factory=list
    )


# ============================================================
# PROPS / OBJECTS
# ============================================================

class MaterialSpec(StrictModel):
    material_type: MaterialType

    finish: Optional[str] = None

    color: Optional[ColorSpec] = None

    texture_description: Optional[str] = None

    reflectivity: Optional[str] = None


class PropStateDefinition(StrictModel):
    """
    Possible states of a prop.
    Actual current state belongs to continuity state.
    """

    state_id: str

    description: str

    visual_changes: list[str] = Field(
        default_factory=list
    )


class PropEntity(EntityBase):
    entity_type: Literal["prop"] = "prop"

    category: PropCategory = PropCategory.OTHER

    materials: list[MaterialSpec] = Field(
        default_factory=list
    )

    dimensions_description: Optional[str] = None

    shape_description: Optional[str] = None

    color_palette: list[ColorSpec] = Field(
        default_factory=list
    )

    default_state: Optional[str] = None

    possible_states: list[PropStateDefinition] = Field(
        default_factory=list
    )

    interactable: bool = False

    movable: bool = False

    prop_rules: list[str] = Field(
        default_factory=list
    )


# ============================================================
# ENTITY RELATIONSHIPS
# ============================================================

class EntityRelationship(StrictModel):
    relationship_id: str

    source_entity_id: str

    target_entity_id: str

    relationship_type: str

    description: Optional[str] = None

    bidirectional: bool = False


# ============================================================
# ASSET REGISTRY
# ============================================================

class AssetEntity(StrictModel):
    asset_id: str

    name: str

    asset_type: AssetType

    uri: Optional[str] = None

    description: Optional[str] = None

    associated_entity_ids: list[str] = Field(
        default_factory=list
    )

    metadata: dict = Field(default_factory=dict)


# ============================================================
# MAIN REGISTRY
# ============================================================

class Registry(StrictModel):

    schema_version: str = "1.0"

    project_id: str

    characters: dict[str, CharacterEntity] = Field(
        default_factory=dict
    )

    locations: dict[str, LocationEntity] = Field(
        default_factory=dict
    )

    props: dict[str, PropEntity] = Field(
        default_factory=dict
    )

    assets: dict[str, AssetEntity] = Field(
        default_factory=dict
    )

    relationships: list[EntityRelationship] = Field(
        default_factory=list
    )

    @model_validator(mode="before")
    @classmethod
    def align_collection_keys(cls, data):
        if not isinstance(data, dict):
            return data
        for collection_name in ("characters", "locations", "props", "assets"):
            col = data.get(collection_name)
            if isinstance(col, dict):
                aligned = {}
                for k, v in col.items():
                    if isinstance(v, dict):
                        item_id = v.get("entity_id") or v.get("asset_id")
                        aligned[item_id or k] = v
                    else:
                        aligned[k] = v
                data[collection_name] = aligned
        return data

    @model_validator(mode="after")
    def validate_registry(self):

        # ----------------------------------------------------
        # Check dictionary keys against entity IDs
        # ----------------------------------------------------

        collections = {
            "characters": self.characters,
            "locations": self.locations,
            "props": self.props,
            "assets": self.assets,
        }

        for collection_name, collection in collections.items():
            for key, entity in collection.items():
                expected_id = (
                    entity.asset_id
                    if collection_name == "assets"
                    else entity.entity_id
                )
                if key != expected_id:
                    raise ValueError(
                        f"{collection_name}: key {key} "
                        f"does not match id "
                        f"{expected_id}"
                    )

        # ----------------------------------------------------
        # Build global entity ID set
        # ----------------------------------------------------

        all_entities = {
            **self.characters,
            **self.locations,
            **self.props,
        }

        entity_ids = set(all_entities.keys())
        asset_ids = set(self.assets.keys())

        # ----------------------------------------------------
        # Validate location contents
        # ----------------------------------------------------

        for location in self.locations.values():

            for entity_id in location.contained_entities:
                if entity_id not in entity_ids:
                    raise ValueError(
                        f"Unknown entity in location: {entity_id}"
                    )

            for anchor in location.spatial_anchors:
                for entity_id in anchor.connected_entities:
                    if entity_id not in entity_ids:
                        raise ValueError(
                            f"Unknown entity in anchor: {entity_id}"
                        )

        # ----------------------------------------------------
        # Validate relationships
        # ----------------------------------------------------

        relationship_ids = set()

        for relationship in self.relationships:

            if relationship.relationship_id in relationship_ids:
                raise ValueError("Duplicate relationship ID")

            relationship_ids.add(relationship.relationship_id)

            if relationship.source_entity_id not in entity_ids:
                raise ValueError(
                    f"Unknown source entity: "
                    f"{relationship.source_entity_id}"
                )

            if relationship.target_entity_id not in entity_ids:
                raise ValueError(
                    f"Unknown target entity: "
                    f"{relationship.target_entity_id}"
                )

        # ----------------------------------------------------
        # Validate asset references
        # ----------------------------------------------------

        for entity in all_entities.values():

            for reference in entity.visual_references:
                if reference.asset_id not in asset_ids:
                    raise ValueError(
                        f"Unknown asset reference: "
                        f"{reference.asset_id}"
                    )

        for asset in self.assets.values():
            for entity_id in asset.associated_entity_ids:
                if entity_id not in entity_ids:
                    raise ValueError(
                        f"Unknown associated entity: {entity_id}"
                    )

        return self

llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
    temperature=0.2,
)

registry_generator = llm.with_structured_output(
    Registry
)

prompt  = ChatPromptTemplate.from_messages([
    ("system", """
Generate a Registry from the provided inputs.
Extract characters, locations, props, assets, and relationships.
Assign unique, stable IDs. Preserve existing IDs.
Dictionary keys in `characters`, `locations`, `props`, and `assets` MUST exactly equal each item's `entity_id`.
Maintain canonical visual identities.
Avoid duplicates and unsupported assumptions.
Return only valid Pydantic Registry output.
"""),
    ("human", """
Script: {script}
Global_Config: {global_config}
Reference : {ref}
""")
])

registry_chain = prompt | registry_generator

def get_registry(
    script: str,
    conf: str,
    ref: str = "",
    output_path: Path | str = Path("registry.json"),
) -> Registry:
    registry = registry_chain.invoke({
        "script": script,
        "global_config": conf,
        "ref": ref,
    })
    config_path = Path(output_path)
    config_path.parent.mkdir(parents=True, exist_ok=True)

    config_path.write_text(
        json.dumps(
            registry.model_dump(mode="json"),
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return registry