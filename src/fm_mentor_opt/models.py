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


class GameTime(BaseModel):
    """A player's matches for your club this season, from the save's season statistics."""

    starts: int = Field(0, ge=0)
    sub_apps: int = Field(0, ge=0)  # appearances from the bench
    minutes: int = Field(0, ge=0)  # for the first team
    rating: float | None = None  # average first-team match rating, None before a rated game
    other_minutes: int = Field(0, ge=0)  # for the club's other teams (U21, U18, reserves...)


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
    contract_end: date | None = None  # when his contract with your club runs out
    years_at_club: float | None = None
    personality: Personality | None = None  # None when the save could not be decoded
    morale: str | None = None  # FM's morale label, e.g. "very_good"; None when not in the save
    game_time: GameTime | None = None  # this season; None when the save doesn't say
    promised_game_time: date | None = None  # due date of a playing-time promise you made him


class MentoringGroup(BaseModel):
    label: str
    member_uids: list[int]
    number: int | None = None  # FM's own id for the group (stays put when others are deleted)


def fm_group_name(label: str | None, number: int | None, position: int) -> str:
    """The name FM shows for a group: its label, else "Mentoring Group <its number>"."""
    if label:
        return label
    return f"Mentoring Group {number if number is not None else position + 1}"


class Loan(BaseModel):
    """One of your players out on loan, with this season's games at the loan club."""

    uid: int
    name: str
    age: int | None = None
    club: str | None = None  # the loan club
    start: date | None = None
    end: date | None = None
    starts: int = 0
    sub_apps: int = 0
    minutes: int = 0
    rating: float | None = None
    potential: int | None = None


class Promise(BaseModel):
    """A promise you made to a player. FM doesn't store whether it was kept."""

    uid: int
    # "playing_time", "position_and_role", or "unnamed" (a code fmsave doesn't name)
    kind: str
    kind_code: int | None = None
    made_on: date | None = None
    deadline: date | None = None
    role: str | None = None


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
    club_uid: int | None = None  # the club's id in the save, so it can be read again
    club_guessed: bool = False  # the save didn't say for sure which club is the user's
    fm_build: str | None = None  # the FM version that wrote the save, e.g. "27.1.1+2412345"
    # False when the save reader couldn't give the current mentoring groups (it reads them
    # only for a club it can confirm, which fails in some online saves). The plan still works.
    groups_read: bool = True
    loans: list[Loan] = Field(default_factory=list)  # your players out on loan (season extras)
    promises: list[Promise] = Field(default_factory=list)  # every promise you made (season extras)

    def by_uid(self) -> dict[int, Player]:
        return {p.uid: p for p in self.players}


class MarketPlayer(BaseModel):
    """A player at another club (or a free agent) who could be signed as a mentor."""

    player: Player
    club_name: str | None = None  # None for a free agent
    fee: int | None = None  # transfer value in the save's money unit; 0 for a free agent
    wage: int | None = None  # current weekly wage, same unit
    contract_end: date | None = None
    free_agent: bool = False


class Market(BaseModel):
    """Everyone in the save who could mentor at your club, plus your budget if the save has it."""

    candidates: list[MarketPlayer] = Field(default_factory=list)
    transfer_budget: int | None = None  # what's left of it, in the save's money unit
    wage_room: int | None = None  # weekly wage budget minus weekly payroll
    searched: int = 0  # players looked at across the whole database
