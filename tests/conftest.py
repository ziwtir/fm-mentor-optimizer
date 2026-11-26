from pathlib import Path

import pytest

from fm_mentor_opt.adapter import load_json
from fm_mentor_opt.audit import audit_squad
from fm_mentor_opt.models import Personality, Player, Squad

FIXTURE = Path(__file__).parent / "fixtures" / "sample_squad.json"


@pytest.fixture
def squad() -> Squad:
    return load_json(FIXTURE)


@pytest.fixture
def report(squad):
    return audit_squad(squad)


def make_player(uid: int, age: int, quality: int = 15, **kw) -> Player:
    """A player whose hidden personality and determination all equal `quality`."""
    personality = Personality(**{f: quality for f in Personality.model_fields} | {"controversy": 5})
    defaults = dict(
        uid=uid,
        name=f"P{uid}",
        age=age,
        current_ability=120,
        potential_ability=150,
        determination=quality,
        leadership=12,
        reputation=uid,
        squad_status=None,
        years_at_club=2.0,
        personality=personality,
    )
    return Player(**(defaults | kw))
