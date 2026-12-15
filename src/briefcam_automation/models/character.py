"""Character domain models."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

UNKNOWN_LOCATION_NAME = "unknown"


class LocationRef(BaseModel):
    """Location reference embedded in a character; ``url`` is empty when unknown."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    name: str
    url: str


class Character(BaseModel):
    """A validated Rick and Morty character. Unknown API fields are ignored."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    id: int = Field(gt=0)
    name: str = Field(min_length=1)
    status: str
    species: str
    location: LocationRef
    image: HttpUrl


class LocationComparison(StrEnum):
    """Outcome of comparing two characters' locations."""

    SAME = "SAME"
    DIFFERENT = "DIFFERENT"
    UNDETERMINED = "UNDETERMINED"
