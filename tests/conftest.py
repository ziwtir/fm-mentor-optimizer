import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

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


# A fake fmsave module shaped like fmsave's records, so no real save file is needed.
class FakeTable(list):
    def where(self, **kw):
        # Like fmsave: filtering on a field the records don't have is an error, not "no rows".
        unknown = [k for k in kw if self and not hasattr(self[0], k)]
        if unknown:
            raise ValueError(f"unknown fields: {', '.join(unknown)}")
        return FakeTable(r for r in self if all(getattr(r, k) == v for k, v in kw.items()))


class FakeSave:
    def __init__(self, players, groups, clubs, all_clubs=None):
        self._p, self._g, self._c = players, groups, clubs
        self._all = all_clubs if all_clubs is not None else [NS(uid=7, name="Test United")]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def close(self):  # fmsave.Save.close
        self.closed = True

    def managed_clubs(self):
        if isinstance(self._c, Exception):  # fmsave can refuse to say, see test_club_dispute
            raise self._c
        return self._c

    # In fmsave these readers look up the managed club first, so they fail the same way.
    def finances(self):
        self.managed_clubs()
        return FakeTable()

    def tactics(self):
        self.managed_clubs()
        return FakeTable()

    def player_promises(self):
        self.managed_clubs()
        return FakeTable()

    def players(self):
        return FakeTable(self._p)

    def mentoring(self):
        # fmsave reads groups only for the club it confirms the manager runs: when it can't
        # say (managed_clubs raises) mentoring raises the same error, and with no managed
        # club there are no groups to read.
        if not self.managed_clubs():
            return FakeTable()
        return self._g

    def training(self):
        self.managed_clubs()
        return FakeTable()

    def clubs(self):
        return FakeTable(self._all)


@pytest.fixture
def fake_fmsave(monkeypatch):
    def install(players, groups=(), clubs=None, all_clubs=None):
        clubs = [NS(club_uid=7, club_name="Test United")] if clubs is None else clubs
        mod = types.ModuleType("fmsave")
        mod.open = lambda path: FakeSave(players, list(groups), clubs, all_clubs)
        monkeypatch.setitem(sys.modules, "fmsave", mod)

    return install
