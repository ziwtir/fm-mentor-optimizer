"""Our own clean data models.

Everything downstream (audit, solver, tests) depends only on these, never on fmsave
directly. If an FM27 patch changes the save layout, only adapter.py has to change.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

UNITS = ("GK", "DEF", "MID", "ATT")


class Personality(BaseModel):
    """FM's 8 hidden personality attributes, on the usual 1-20 scale."""

    adaptability: int = Field(10, ge=1, le=20)
    ambition: int = Field(10, ge=1, le=20)
    loyalty: int = Field(10, ge=1, le=20)
    pressure: int = Field(10, ge=1, le=20)
    professionalism: int = Field(10, ge=1, le=20)
    sportsmanship: int = Field(10, ge=1, le=20)
    temperament: int = Field(10, ge=1, le=20)
    controversy: int = Field(10, ge=1, le=20)


class Player(BaseModel):
    uid: int
    name: str
    age: int = Field(ge=13, le=50)
    unit: str = "MID"  # one of UNITS
    current_ability: int = Field(ge=0, le=200)
    potential_ability: int | None = Field(None, ge=0, le=200)
    determination: int = Field(ge=1, le=20)
    leadership: int = Field(10, ge=1, le=20)
    reputation: int = 0
    squad_status: str | None = None  # e.g. "key_player", "breakthrough_prospect"
    years_at_club: float | None = None
    personality: Personality | None = None  # None when the save could not be decoded


class MentoringGroup(BaseModel):
    label: str
    member_uids: list[int]
    number: int | None = None  # FM's own id for the group (stays put when others are deleted)


class Squad(BaseModel):
    club_name: str
    players: list[Player]
    mentoring_groups: list[MentoringGroup] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)  # plain-English warnings for the user
    left_out: dict[str, int] = Field(default_factory=dict)  # e.g. {"other_teams": 18}
    game_date: date | None = None  # in-game date of the save
    team_id: int | None = None  # the first team's id in the save
    # Youth/reserve players at the club. FM won't mentor them there, but some are worth promoting.
    prospects: list[Player] = Field(default_factory=list)

    def by_uid(self) -> dict[int, Player]:
        return {p.uid: p for p in self.players}
