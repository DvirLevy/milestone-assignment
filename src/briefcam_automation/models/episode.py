"""Episode domain models and the paginated response envelope."""

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


def character_id_from_url(url: str) -> int:
    """Extract the numeric id from a character URL such as ``.../api/character/42``."""
    last_segment = url.rstrip("/").rsplit("/", 1)[-1]
    if not last_segment.isdecimal() or int(last_segment) <= 0:
        raise ValueError("character URL does not end with a positive integer id")
    return int(last_segment)


class Episode(BaseModel):
    """An episode with the URLs of the characters appearing in it."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    id: int = Field(gt=0)
    name: str
    episode: str
    characters: list[HttpUrl]

    @field_validator("characters")
    @classmethod
    def _urls_end_with_id(cls, urls: list[HttpUrl]) -> list[HttpUrl]:
        for url in urls:
            character_id_from_url(str(url))
        return urls

    @property
    def character_ids(self) -> list[int]:
        """Distinct character ids, in order of first appearance."""
        return list(dict.fromkeys(character_id_from_url(str(url)) for url in self.characters))


class PageInfo(BaseModel):
    """Pagination metadata."""

    model_config = ConfigDict(extra="ignore")

    count: int = Field(ge=0)
    pages: int = Field(ge=0)
    next: HttpUrl | None = None


class EpisodePage(BaseModel):
    """One page of the episode list."""

    model_config = ConfigDict(extra="ignore")

    info: PageInfo
    results: list[Episode]
