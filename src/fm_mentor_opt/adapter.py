"""Load a Squad from an FM save (via fmsave) or from a JSON file.

This is the only module that knows fmsave exists. fmsave's records are converted into
our own models straight away, defensively (getattr with fallbacks), because save
layouts can shift between FM27 patches and fmsave returns None for values it cannot read.
"""

from __future__ import annotations

import os
import re
import statistics
import sys
import threading
import unicodedata
import warnings
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .models import (
    GameTime,
    Loan,
    Market,
    MarketPlayer,
    MentoringGroup,
    Personality,
    Player,
    Promise,
    Squad,
    fm_group_name,
)

PERSONALITY_FIELDS = tuple(Personality.model_fields)

# fmsave Positions field -> our unit
_POSITION_UNITS = {
    "gk": "GK",
    "sw": "DEF", "dl": "DEF", "dc": "DEF", "dr": "DEF", "wbl": "DEF", "wbr": "DEF",
    "dm": "MID", "ml": "MID", "mc": "MID", "mr": "MID",
    "aml": "ATT", "amc": "ATT", "amr": "ATT", "stc": "ATT",
}  # fmt: skip


# ---------------------------------------------------------------- JSON


# Youth and reserve players up to this age are read as possible promotions (the UI filters
# further by the mentee age the user picks).
MAX_PROSPECT_AGE = 23


def load_json(path: str | Path) -> Squad:
    return Squad.model_validate_json(Path(path).read_text(encoding="utf-8"))


def save_json(squad: Squad, path: str | Path) -> None:
    Path(path).write_text(squad.model_dump_json(indent=2), encoding="utf-8")


def anonymize(squad: Squad) -> Squad:
    """Replace names and uids so a fixture can be committed or shared safely."""
    uid_map = {p.uid: 1000 + i for i, p in enumerate(squad.players)}
    players = [
        p.model_copy(update={"uid": uid_map[p.uid], "name": f"Player {i + 1}"})
        for i, p in enumerate(squad.players)
    ]
    groups = [
        MentoringGroup(
            label=f"Mentoring Group {i + 1}",
            member_uids=[uid_map[u] for u in g.member_uids if u in uid_map],
        )
        for i, g in enumerate(squad.mentoring_groups)
    ]
    return Squad(club_name="Sample FC", players=players, mentoring_groups=groups)


# ---------------------------------------------------------------- helpers


def unit_from_positions(positions: Any) -> str:
    """Pick the unit of the position the player is most familiar with."""
    best_field, best_value = None, -1
    for field, _unit in _POSITION_UNITS.items():
        value = getattr(positions, field, None)
        if isinstance(value, int) and value > best_value:
            best_field, best_value = field, value
    return _POSITION_UNITS[best_field] if best_field and best_value > 0 else "MID"


def to_twenty_scale(values: dict[str, int]) -> dict[str, int]:
    """Personality values should be 1-20. If a save stores them on a 1-100 scale, convert."""
    if values and max(values.values()) > 20:
        values = {k: round(v / 5) for k, v in values.items()}
    return {k: min(20, max(1, v)) for k, v in values.items()}


def _birthday(born: date, years: int) -> date:
    try:
        return born.replace(year=born.year + years)
    except ValueError:  # born on 29 February
        return date(born.year + years, 3, 1)


def estimate_game_date(birth_dates_and_ages: list[tuple[date, int]]) -> date | None:
    """Work out the in-game date from players' birthdays and ages.

    A player aged N was born at least N and less than N+1 years ago, so each player narrows
    the date to a one-year window. Across a whole squad the windows overlap in a span of
    days; we take its middle. If the data disagrees (bad values), fall back to a median.
    """
    if not birth_dates_and_ages:
        return None
    lows = [_birthday(born, age) for born, age in birth_dates_and_ages]
    highs = [_birthday(born, age + 1) for born, age in birth_dates_and_ages]
    low, high = max(lows), min(highs)
    if low < high:
        return date.fromordinal((low.toordinal() + high.toordinal() - 1) // 2)
    return date.fromordinal(int(statistics.median(d.toordinal() + 182 for d in lows)))


def _save_info(career_save: Any) -> Any:
    """fmsave's SaveInfo (game, build, in-game date). A property now; tolerate a method."""
    try:
        info = getattr(career_save, "info", None)
        return info() if callable(info) else info
    except Exception:  # noqa: BLE001
        return None


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _save_date(career_save: Any) -> date | None:
    """The save's own in-game date. fmsave keeps it on SaveInfo.game_date."""
    found = _as_date(getattr(_save_info(career_save), "game_date", None))
    if found:
        return found
    for name in ("game_date", "current_date", "in_game_date"):  # older or test shapes
        value = getattr(career_save, name, None)
        try:
            found = _as_date(value() if callable(value) else value)
        except Exception:  # noqa: BLE001
            found = None
        if found:
            return found
    return None


def _save_fm_build(career_save: Any) -> str | None:
    build = getattr(_save_info(career_save), "build", None)
    return build if isinstance(build, str) and build else None


SEASON_KINDS = ("league", "cup", "continental")  # what adds up to a season without "overall"


def _kind(row: Any) -> str:
    kind = getattr(row, "kind", None)
    return str(getattr(kind, "value", kind) or "").lower()


def season_rows(career_save: Any) -> list[Any]:
    """Every season-statistics row in the save, or none. Never raises."""
    try:
        return list(career_save.player_season_stats())
    except Exception:  # noqa: BLE001 - unsupported build or no statistics yet
        return []


def read_game_time(
    career_save: Any, club_uid: int, first_team: int | None, rows: list[Any] | None = None
) -> dict[int, GameTime]:
    """Each player's matches for your club this season, by uid.

    fmsave gives one row per competition type per team. The "overall" row is the season
    total the squad screen shows; where a team has none, league, cup and continental rows are
    added up instead. First-team matches count fully, the club's other teams (U21, U18,
    reserves) go into other_minutes. Never raises: no statistics just means no game time.
    """
    if rows is None:
        rows = season_rows(career_save)
    teams: dict[tuple[int, Any], dict[str, list[Any]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        uid = getattr(r, "player_uid", None)
        if uid is None or getattr(r, "club_uid", None) != club_uid:
            continue
        teams[(uid, getattr(r, "team_id", None))][_kind(r)].append(r)

    out: dict[int, GameTime] = {}
    for (uid, team), by_kind in teams.items():
        chosen = by_kind.get("overall") or [r for k in SEASON_KINDS for r in by_kind.get(k, [])]
        if not chosen:
            continue
        minutes = sum(int(getattr(r, "minutes", 0) or 0) for r in chosen)
        current = out.get(uid, GameTime())
        if first_team is not None and team == first_team:
            ratings = [getattr(r, "average_rating", None) for r in by_kind.get("overall", [])]
            out[uid] = current.model_copy(
                update={
                    "starts": current.starts + sum(int(r.starts or 0) for r in chosen),
                    "sub_apps": current.sub_apps
                    + sum(int(getattr(r, "substitute_appearances", 0) or 0) for r in chosen),
                    "minutes": current.minutes + minutes,
                    "rating": next((round(x, 2) for x in ratings if x is not None), None),
                }
            )
        else:
            out[uid] = current.model_copy(update={"other_minutes": current.other_minutes + minutes})
    return out


def read_playing_time_promises(career_save: Any, club_uid: int) -> dict[int, date | None]:
    """Playing-time promises you made, by player uid, with their due dates.

    fmsave marks these fields unconfirmed and reads them only on some FM27 builds, so this is
    information to show, never something the plan depends on. Never raises.
    """
    try:
        rows = list(career_save.player_promises())
    except Exception:  # noqa: BLE001 - unsupported build, or no managed club to read them for
        return {}
    out: dict[int, date | None] = {}
    for r in rows:
        kind = getattr(r, "kind", None)
        label = getattr(getattr(kind, "label", None), "name", None)
        if label != "PLAYING_TIME" and getattr(kind, "raw", None) != 1:
            continue
        if getattr(r, "club_uid", club_uid) != club_uid or getattr(r, "player_uid", None) is None:
            continue
        out[r.player_uid] = _as_date(getattr(r, "deadline", None))
    return out


PROMISE_KINDS = {"PLAYING_TIME": "playing_time", "PREFERRED_POSITION_AND_ROLE": "position_and_role"}
PROMISE_CODES = {1: "playing_time", 208: "position_and_role"}


def read_promises(career_save: Any, club_uid: int) -> list[Promise]:
    """Every promise you made, of any kind. A kind fmsave doesn't name keeps its raw code.

    fmsave marks these fields unconfirmed, so they're shown, never used by the plan. Never raises.
    """
    try:
        rows = list(career_save.player_promises())
    except Exception:  # noqa: BLE001 - unsupported build, or no managed club to read them for
        return []
    out = []
    for r in rows:
        uid = getattr(r, "player_uid", None)
        if uid is None or getattr(r, "club_uid", club_uid) != club_uid:
            continue
        kind = getattr(r, "kind", None)
        raw = getattr(kind, "raw", None)
        label = getattr(getattr(kind, "label", None), "name", None)
        name = PROMISE_KINDS.get(label) or PROMISE_CODES.get(raw) or "unnamed"
        role = getattr(r, "role", None)
        out.append(
            Promise(
                uid=uid,
                kind=name,
                kind_code=raw if isinstance(raw, int) else None,
                made_on=_as_date(getattr(r, "made_on", None)),
                deadline=_as_date(getattr(r, "deadline", None)),
                role=role if isinstance(role, str) else None,
            )
        )
    return out


def _season_totals(rows: list[Any]) -> tuple[int, int, int, float | None]:
    """Starts, sub appearances, minutes and rating from one player's rows at one club."""
    by_kind: dict[str, list[Any]] = defaultdict(list)
    for r in rows:
        by_kind[_kind(r)].append(r)
    chosen = by_kind.get("overall") or [r for k in SEASON_KINDS for r in by_kind.get(k, [])]
    ratings = [getattr(r, "average_rating", None) for r in by_kind.get("overall", [])]
    return (
        sum(int(getattr(r, "starts", 0) or 0) for r in chosen),
        sum(int(getattr(r, "substitute_appearances", 0) or 0) for r in chosen),
        sum(int(getattr(r, "minutes", 0) or 0) for r in chosen),
        next((round(x, 2) for x in ratings if x is not None), None),
    )


def read_loans(career_save: Any, club_uid: int, rows: list[Any]) -> list[Loan]:
    """Your players out on loan, with this season's games at the loan club. Never raises."""
    try:
        table = career_save.players()
        try:
            loaned = list(table.where(loan_parent_club_uid=club_uid))
        except Exception:  # noqa: BLE001 - this field can't be filtered on: look at everyone
            loaned = [p for p in career_save.players() if is_loaned_out(p, club_uid)]
    except Exception:  # noqa: BLE001 - unsupported build
        return []
    by_player: dict[tuple[int, Any], list[Any]] = defaultdict(list)
    wanted = {p.uid for p in loaned}
    for r in rows:
        uid = getattr(r, "player_uid", None)
        if uid in wanted:
            by_player[(uid, getattr(r, "club_uid", None))].append(r)
    out = []
    for p in loaned:
        if not is_loaned_out(p, club_uid):
            continue
        starts, subs, minutes, rating = _season_totals(
            by_player.get((p.uid, getattr(p, "club_uid", None)), [])
        )
        ability = getattr(p, "ability", None)
        potential = getattr(ability, "potential", None)
        out.append(
            Loan(
                uid=p.uid,
                name=p.name or getattr(p, "common_name", None) or f"Player {p.uid}",
                age=getattr(p, "age", None),
                club=getattr(p, "club_name", None),
                start=_as_date(getattr(p, "loan_start", None)),
                end=_as_date(getattr(p, "loan_end", None)),
                starts=starts,
                sub_apps=subs,
                minutes=minutes,
                rating=rating,
                potential=potential if isinstance(potential, int) else None,
            )
        )
    return out


def _morale(p: Any) -> str | None:
    """fmsave's morale label ("very_good"...). None when absent or not a verified label."""
    value = getattr(p, "morale", None)
    if not isinstance(value, str) or not value or value == "unknown":
        return None
    return value


def _personality(raw: Any) -> Personality | None:
    if raw is None:
        return None
    values = {f: getattr(raw, f, None) for f in PERSONALITY_FIELDS}
    if any(not isinstance(v, int) for v in values.values()) or not any(values.values()):
        return None
    return Personality(**to_twenty_scale(values))


def _squad_status(p: Any) -> str | None:
    status = getattr(getattr(p, "contract", None), "squad_status", None)
    text = getattr(status, "label_text", None)
    return None if text in (None, "unknown") else text


# ---------------------------------------------------------------- fmsave


def build_notes(warning_messages: list[str], skipped: list[str]) -> list[str]:
    """Turn fmsave's technical warnings into one or two sentences a player can act on."""
    notes = []
    builds = {
        m.group(1)
        for text in warning_messages
        if "unverified build" in text and (m := re.search(r"build (\S+), an unverified", text))
    }
    if builds:
        notes.append(
            f"This save is from FM27 build {sorted(builds)[0]}, which the save reader hasn't "
            "fully verified yet. Groups should still be sensible, but a few values may be off."
        )
    elif any("failed" in text.lower() for text in warning_messages):
        notes.append("Some data in this save failed the reader's checks. Values may be off.")
    if skipped:
        notes.append(
            f"Skipped {len(skipped)} player(s) whose data couldn't be read: {', '.join(skipped)}."
        )
    return notes


def first_team_id(rows: list[tuple[int | None, int | None, int]]) -> int | None:
    """Pick the senior team from (team_id, team_slot, current_ability) rows.

    fmsave doesn't say which team slot is the first team, but the senior squad always has
    the highest ability, so the team with the best median ability wins (lower slot on ties).
    """
    abilities: dict[int, list[int]] = defaultdict(list)
    slots: dict[int, int] = {}
    for team_id, slot, ability in rows:
        if team_id is not None:
            abilities[team_id].append(ability)
            slots[team_id] = 99 if slot is None else slot
    if not abilities:
        return None
    return max(abilities, key=lambda t: (statistics.median(abilities[t]), -slots[t], -t))


def choose_club(career_save: Any, clubs: list[Any]) -> Any:
    """Pick the club to work with when the user manages more than one team.

    A manager can run a club and a national team at the same time (or a network game can
    have several human managers). Mentoring only exists at clubs, and nobody is registered
    to a national team, so: prefer the club that has mentoring groups, then the biggest squad.
    """
    if len(clubs) == 1:
        return clubs[0]
    try:
        with_mentoring = {getattr(g, "club_uid", None) for g in career_save.mentoring()}
    except Exception:  # noqa: BLE001 - mentoring unreadable on this build: rely on squad size
        with_mentoring = set()

    def squad_size(club: Any) -> int:
        try:
            return sum(1 for _ in career_save.players().where(club_uid=club.club_uid))
        except Exception:  # noqa: BLE001
            return 0

    return max(clubs, key=lambda c: (c.club_uid in with_mentoring, squad_size(c)))


def is_loaned_out(p: Any, club_uid: int) -> bool:
    return (
        bool(getattr(p, "on_loan", False)) and getattr(p, "loan_parent_club_uid", None) == club_uid
    )


class NoManagedClub(ValueError):
    """The save doesn't say which club the user manages, and nothing else gave it away."""


def disputed_club_uids(message: str) -> list[int]:
    """The club uids in an fmsave error about which club the manager runs.

    fmsave refuses to guess when the manager's contract and the save summary name different
    clubs, and says which: "...contract names club uid 2000183626, but the save summary links
    the manager to club uid 5201835...". Those are the only candidates, so they're worth
    keeping. The summary can name several, comma-separated.
    """
    uids: list[int] = []
    for group in re.findall(r"club uids? (\d+(?:, \d+)*)", message):
        for part in group.split(", "):
            if int(part) not in uids:
                uids.append(int(part))
    return uids


def settle_club(career_save: Any, candidates: list[int]) -> tuple[int | None, str | None]:
    """Which club the user manages, when the save reader couldn't say for sure.

    Only the clubs named in the reader's error are candidates. Nothing else in the save can
    tell them apart: fmsave reads mentoring groups, tactics and training only for the club it
    confirms the manager runs, so in this situation those raise the same error. What's left
    is which candidates have a squad. Exactly one: that's the club. More than one (in an
    online save the other is usually a friend's club) or none: the user is asked, because
    picking the bigger squad would be a coin toss.
    """

    def has_squad(uid: int) -> bool:
        try:
            return any(True for _ in career_save.players().where(club_uid=uid))
        except Exception:  # noqa: BLE001
            return False

    with_players = [uid for uid in candidates if has_squad(uid)]
    if len(with_players) == 1:
        return with_players[0], _club_name(career_save, with_players[0])
    return None, None


@dataclass
class ClubChoice:
    uid: int
    name: str
    how: str  # "managed", "picked" (by the user) or "disputed" (settled from the reader's error)
    problem: str | None = None  # what fmsave said, when it couldn't tell


def resolve_club(career_save: Any, club_uid: int | None = None) -> ClubChoice:
    """The club to read: the one the user picked, else the one the save says they manage.

    fmsave can raise instead of answering, for example when the manager's contract and the
    save summary name different clubs. Players and clubs don't depend on that answer, so the
    app settles it from them rather than refusing to open the save.

    Raises:
        NoManagedClub: Nothing in the save says which club is yours. The user picks it.
    """
    if club_uid is not None:
        return ClubChoice(club_uid, _club_name(career_save, club_uid) or "My Club", "picked")
    problem: str | None = None
    try:
        clubs = list(career_save.managed_clubs())
    except Exception as exc:  # noqa: BLE001 - settled below from the rest of the save
        clubs, problem = [], f"{type(exc).__name__}: {exc}"
    if clubs:
        club = choose_club(career_save, clubs)
        name = getattr(club, "club_name", None) or getattr(club, "name", None)
        return ClubChoice(club.club_uid, name or "My Club", "managed")
    candidates = disputed_club_uids(problem or "")
    uid, name = settle_club(career_save, candidates)
    if uid is None:
        raise NoManagedClub(problem)
    return ClubChoice(uid, name or "My Club", "disputed", problem)


def save_build(warning_messages: list[str]) -> str | None:
    for text in warning_messages:
        m = re.search(r"build (\d+\.\d+\.\d+\+\d+)", text)
        if m:
            return m.group(1)
    return None


class SaveLoad:
    """A save read far enough for the plan, still open for the slower season extras.

    Game time needs fmsave's season statistics, which add a fifth or so to reading a big
    save. So the app shows the plan from `squad` straight away and calls finish() in the
    background. Call finish() or close() exactly once: the save stays open until then.
    """

    def __init__(
        self, career_save: Any, squad: Squad, cleanup: Callable[[], None] | None = None
    ) -> None:
        self._save = career_save
        self.squad = squad
        self._cleanup = cleanup
        self._closed = False
        self._lock = threading.Lock()

    def finish(self) -> Squad:
        """The squad with game time and promises added. Never raises for missing extras."""
        with self._lock:
            if self._closed:
                return self.squad
            try:
                return with_season_extras(self._save, self.squad)
            finally:
                self._close()

    def close(self) -> None:
        with self._lock:
            self._close()

    def _close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            close = getattr(self._save, "close", None)
            if callable(close):
                close()
        finally:
            if self._cleanup is not None:
                self._cleanup()


def with_season_extras(career_save: Any, squad: Squad) -> Squad:
    """Add this season's game time, promises and loans to an already read squad."""
    if squad.club_uid is None:
        return squad
    rows = season_rows(career_save)
    game_time = read_game_time(career_save, squad.club_uid, squad.team_id, rows)
    promises = read_playing_time_promises(career_save, squad.club_uid)
    loans = read_loans(career_save, squad.club_uid, rows)
    all_promises = read_promises(career_save, squad.club_uid)

    def add(p: Player) -> Player:
        return p.model_copy(
            update={
                # Statistics read but no row: he hasn't played. Nothing read: unknown.
                "game_time": game_time.get(p.uid, GameTime() if game_time else None),
                "promised_game_time": promises.get(p.uid),
            }
        )

    return squad.model_copy(
        update={
            "players": [add(p) for p in squad.players],
            "prospects": [add(p) for p in squad.prospects],
            "loans": loans,
            "promises": all_promises,
        }
    )


# Told when reading a save moves on: "club", then "players" ({"club": name}), then "groups"
# ({"players": how many at the club}). It may raise to stop the read; the save is then closed.
StageFn = Callable[[str, dict[str, Any]], None]


def start_load(
    path: str | Path,
    club_uid: int | None = None,
    cleanup: Callable[[], None] | None = None,
    stage: StageFn | None = None,
) -> SaveLoad:
    """Open a save and read the plan's data. Pass club_uid when the user picked their club.

    The save is left open in the returned SaveLoad. On failure it is closed again (and
    cleanup run) before the error is raised.
    """
    try:
        import fmsave
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("fmsave is not installed. Run: uv add fmsave") from exc

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        career_save = None
        try:
            career_save = fmsave.open(str(path))
            read = _read_save(career_save, club_uid, stage)
        except BaseException as exc:
            try:
                if career_save is not None:
                    career_save.close()
            finally:
                if cleanup is not None:
                    cleanup()
            if isinstance(exc, NoManagedClub):
                raise _no_club_message(exc, [str(w.message) for w in caught]) from None
            raise
    squad = _squad_from(read, [str(w.message) for w in caught])
    return SaveLoad(career_save, squad, cleanup)


def load_save(
    path: str | Path,
    club_uid: int | None = None,
    extras: bool = True,
    stage: StageFn | None = None,
) -> Squad:
    """Read a save in one go. Pass club_uid when the user has told us which club is theirs."""
    staged = start_load(path, club_uid, stage=stage)
    if extras:
        return staged.finish()
    staged.close()
    return staged.squad


def _no_club_message(exc: NoManagedClub, warning_messages: list[str]) -> NoManagedClub:
    if exc.args and exc.args[0]:  # the save reader couldn't tell: the user picks
        return NoManagedClub(
            "The save reader couldn't tell which club you manage in this save, so "
            f"please pick it. Details: {exc.args[0]}"
        )
    build = save_build(warning_messages)
    return NoManagedClub(
        "Couldn't find the club you manage in this save. If you're between jobs, or only "
        "manage a national team, there's no club squad to work with yet. Otherwise, this "
        "save's FM build"
        + (f" ({build})" if build else "")
        + " may not be fully supported by the save reader yet. Please report it with that "
        "build number at github.com/ziwtir/fm-mentor-optimizer/issues."
    )


def _squad_from(read: _SaveRead, warning_messages: list[str]) -> Squad:
    club_name, choice = read.club_name, read.choice
    notes = build_notes(warning_messages, read.skipped)
    if choice.how == "picked":
        notes.append(f"Using {club_name}, the club you picked for this save.")
    elif choice.how == "disputed":
        notes.append(
            f"The save names two different clubs as yours, so the app used {club_name}, the "
            "only one of them with a squad. If that's wrong, click Not your club?"
        )
    if not read.groups_read:
        notes.append(
            "The save reader couldn't read your current mentoring groups from this save, so "
            "the plan can't tell which groups you've already set up or which to break up: "
            "tick each step yourself once it's done in FM. The recommended groups don't "
            "depend on them."
        )
    return Squad(
        club_name=club_name,
        players=read.players,
        mentoring_groups=read.groups,
        notes=notes,
        left_out=read.left_out,
        game_date=read.game_date,
        team_id=read.team_id,
        prospects=read.prospects,
        club_uid=choice.uid,
        club_guessed=choice.how == "disputed",
        fm_build=read.fm_build,
        groups_read=read.groups_read,
    )


def club_id(club: Any) -> int | None:
    """A club record's id. fmsave's club records call it `uid`; other tables say `club_uid`."""
    uid = getattr(club, "uid", None)
    return uid if uid is not None else getattr(club, "club_uid", None)


def _club_name(career_save: Any, club_uid: int) -> str | None:
    try:
        for c in career_save.clubs():
            if club_id(c) == club_uid:
                return getattr(c, "name", None) or getattr(c, "club_name", None)
    except Exception:  # noqa: BLE001
        return None
    return None


@dataclass
class _SaveRead:
    club_name: str
    players: list[Player]
    groups: list[MentoringGroup]
    skipped: list[str]
    left_out: dict[str, int]
    game_date: date | None
    choice: ClubChoice
    team_id: int | None
    prospects: list[Player]
    fm_build: str | None
    groups_read: bool = True


def read_current_groups(
    career_save: Any, club_uid: int, senior: int | None
) -> list[MentoringGroup] | None:
    """The mentoring groups set up at the club's first team, or None if they can't be read.

    fmsave reads groups only for the club it confirms the manager runs. In some online saves
    it can't confirm one (the manager's contract and the save summary name different clubs),
    and then mentoring() raises the same error even after the user has picked their club.
    The plan doesn't need the current groups, so that must not stop the save opening.
    """
    try:
        rows = list(career_save.mentoring())
    except Exception:  # noqa: BLE001 - optional: the plan works without them
        return None
    groups = []
    for g in rows:
        if getattr(g, "club_uid", club_uid) not in (club_uid, None):
            continue
        if senior is not None and getattr(g, "team_id", senior) != senior:
            continue  # a youth team's groups
        groups.append(
            MentoringGroup(
                label=fm_group_name(g.label, getattr(g, "group_number", None), len(groups)),
                member_uids=[u for u in g.member_uids if u is not None],
                number=getattr(g, "group_number", None),
            )
        )
    return groups


def _read_save(career_save: Any, club_uid: int | None, stage: StageFn | None = None) -> _SaveRead:
    """Everything the plan needs from an open save. The slower season extras come later."""
    tell = stage or (lambda name, info: None)
    tell("club", {})
    choice = resolve_club(career_save, club_uid)
    club_uid, club_name = choice.uid, choice.name

    tell("players", {"club": club_name})
    everyone = list(career_save.players().where(club_uid=club_uid))
    tell("groups", {"players": len(everyone)})
    # FM only lets first-team players mentor or be mentored, and not players out on loan.
    senior = first_team_id(
        [
            (getattr(p, "team_id", None), getattr(p, "team_slot", None), p.ability.current)
            for p in everyone
            if not is_loaned_out(p, club_uid)
        ]
    )
    women, ours_women = womens_clubs(career_save, club_uid)
    left_out = {"loaned_out": 0, "other_teams": 0}
    raw_players = []
    youth = []  # U18/U21/reserves: can't be mentored there, but could be promoted
    for p in everyone:
        if is_loaned_out(p, club_uid):
            left_out["loaned_out"] += 1
        elif senior is not None and getattr(p, "team_id", None) != senior:
            left_out["other_teams"] += 1
            same_side = is_womens_player(p, women) == ours_women  # not the women's team
            if same_side and getattr(p, "age", None) is not None and p.age <= MAX_PROSPECT_AGE:
                youth.append(p)
        else:
            raw_players.append(p)

    dated = [
        (p.birth_date, p.age)
        for p in everyone
        if getattr(p, "birth_date", None) and getattr(p, "age", None) is not None
    ]
    try:
        game_date = _save_date(career_save) or estimate_game_date(dated)
    except Exception:  # noqa: BLE001 - an unexpected attribute shape shouldn't stop us
        game_date = estimate_game_date(dated)

    def convert(p: Any) -> Player | None:
        return _to_player(p, game_date)

    players: list[Player] = []
    skipped: list[str] = []
    for p in raw_players:
        player = convert(p)
        if player is None:
            skipped.append(p.name or p.common_name or f"uid {p.uid}")
        else:
            players.append(player)
    prospects = [x for x in (convert(p) for p in youth) if x is not None]

    groups = read_current_groups(career_save, club_uid, senior)
    fm_build = _save_fm_build(career_save)

    return _SaveRead(
        club_name=club_name,
        players=players,
        groups=groups or [],
        skipped=skipped,
        left_out=left_out,
        game_date=game_date,
        choice=choice,
        team_id=senior,
        prospects=prospects,
        fm_build=fm_build,
        groups_read=groups is not None,
    )


def _to_player(
    p: Any,
    game_date: date | None,
    game_time: GameTime | None = None,
    promised: date | None = None,
) -> Player | None:
    """One fmsave player record as our Player, or None if key attributes couldn't be read."""
    name = p.name or p.common_name or f"uid {p.uid}"
    attrs = p.attributes
    if p.age is None or getattr(attrs, "determination", None) is None:
        return None
    years = None
    joined = getattr(p, "club_join_date", None)
    if joined and game_date:
        years = max(0.0, (game_date - joined).days / 365.25)
    return Player(
        uid=p.uid,
        name=name,
        age=p.age,
        unit=unit_from_positions(p.positions),
        current_ability=p.ability.current,
        potential_ability=p.ability.potential,
        determination=min(20, max(1, attrs.determination)),
        leadership=min(20, max(1, getattr(attrs, "leadership", 10) or 10)),
        reputation=getattr(p.reputation, "current", 0) or 0,
        squad_status=_squad_status(p),
        contract_end=_as_date(getattr(getattr(p, "contract", None), "end", None)),
        years_at_club=years,
        personality=_personality(p.personality),
        morale=_morale(p),
        game_time=game_time,
        promised_game_time=promised,
    )


def _latest_budget(career_save: Any, club_uid: int) -> tuple[int | None, int | None]:
    """What's left of the transfer budget, and the weekly wage room, from the save's finances.

    fmsave keeps a monthly finance series for the clubs in the nations the save tracks, which
    normally includes yours. Without one, the user types the budget in.
    """
    try:
        rows = list(career_save.finances().where(club_uid=club_uid))
    except Exception:  # noqa: BLE001 - finances unreadable on this build: ask the user instead
        return None, None
    if not rows:
        return None, None
    last = max(rows, key=lambda r: r.month)
    transfer = getattr(last, "transfer_budget_remaining", None)
    budget = getattr(last, "wage_budget_weekly", None)
    payroll = getattr(last, "wage_payroll_weekly", None)
    room = max(0, budget - payroll) if budget is not None and payroll is not None else None
    return (max(0, transfer) if transfer is not None else None), room


def _fee(p: Any) -> int | None:
    """Transfer value. fmsave leaves it empty when the game stores 0, so count that as 0."""
    value = getattr(p, "transfer_value", None)
    if value is None and str(getattr(p, "transfer_value_state", "")).lower().endswith("zero"):
        return 0
    return value


# Club names that mark a women's side, in the languages of the main women's leagues.
WOMEN_SUFFIXES = (
    " women", " women's", " ladies", " wfc", " w.f.c.", " lfc", " l.f.c.", " femenino",
    " féminin", " féminines", " feminine", " frauen", " femminile", " feminino", " feminina",
    " vrouwen", " dames", " damer", " dam", " kvinner", " kobiet", " ženy", " zhenskiy",
)  # fmt: skip


def _coded_women(club: Any) -> bool:
    """fmsave reads a gender code for each club: 1 is women."""
    code = getattr(club, "gender", None)
    return getattr(code, "raw", code) == 1


def _named_women(name: str | None) -> bool:
    return bool(name) and name.casefold().rstrip().endswith(WOMEN_SUFFIXES)


def womens_clubs(career_save: Any, club_uid: int | None) -> tuple[set[int], bool]:
    """Ids of every women's club in the save (women's sides run by a men's club included),
    and whether your own club is one. Yours goes by the save's code only, never its name."""
    women: set[int] = set()
    ours = False
    try:
        for c in career_save.clubs():
            uid = club_id(c)
            if uid is None:
                continue
            coded = _coded_women(c)
            if coded or _named_women(getattr(c, "name", None)):
                women.add(uid)
            if uid == club_uid:
                ours = coded
    except Exception:  # noqa: BLE001 - clubs unreadable: no filtering rather than no results
        return set(), False
    return women, ours


def is_womens_player(p: Any, women: set[int]) -> bool:
    """Players have no gender field, so this goes by their clubs.

    A women's side run by a men's club (Inter, Arsenal...) is a club record of its own, but
    fmsave gives its players the parent club as club_uid and the women's side as
    team_club_uid, so that one has to be checked too. Free agents go by their past clubs.
    """
    ids = [
        getattr(p, "team_club_uid", None),
        getattr(p, "club_uid", None),
        getattr(p, "loan_parent_club_uid", None),
    ]
    if getattr(p, "club_uid", None) is None:
        contract = getattr(p, "contract", None)
        ids += [*(getattr(contract, "chain_club_uids", None) or ())]
        ids += [*(getattr(p, "home_grown_club_uids", None) or ())]
    if any(uid in women for uid in ids if uid is not None):
        return True
    return _named_women(getattr(p, "team_club_name", None)) or _named_women(
        getattr(p, "club_name", None)
    )


def load_market(
    path: str | Path,
    club_uid: int,
    min_age: int,
    max_age: int,
    keep: Callable[[Player], bool] | None = None,
) -> Market:
    """Every player at another club, or without one, who could come in as a mentor.

    Only players of the same kind of club as yours (men's or women's) are offered. The whole
    database is read, so this is only run when the user asks for it. `keep` lets the caller
    drop players who'd never be a good mentor before they're kept in memory.
    """
    try:
        import fmsave
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("fmsave is not installed. Run: uv add fmsave") from exc

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # the squad load already reported the save's warnings
        with fmsave.open(str(path)) as career_save:
            transfer, room = _latest_budget(career_save, club_uid)
            women, ours = womens_clubs(career_save, club_uid)
            candidates = []
            searched = 0
            for p in career_save.players():
                if getattr(p, "club_uid", None) == club_uid:
                    continue
                if getattr(p, "loan_parent_club_uid", None) == club_uid:
                    continue  # ours, out on loan
                if is_womens_player(p, women) != ours:
                    continue  # a women's player for a men's club, or the other way round
                searched += 1
                age = getattr(p, "age", None)
                if age is None or not min_age <= age <= max_age or p.personality is None:
                    continue
                player = _to_player(p, None)
                if player is None or (keep is not None and not keep(player)):
                    continue
                free = getattr(p, "club_uid", None) is None
                contract = getattr(p, "contract", None)
                loaned = bool(getattr(p, "on_loan", False))
                owner = getattr(p, "loan_parent_club_name", None) if loaned else None
                candidates.append(
                    MarketPlayer(
                        player=player,
                        club_name=None if free else owner or getattr(p, "club_name", None),
                        fee=0 if free else _fee(p),
                        wage=getattr(contract, "wage", None),
                        contract_end=getattr(contract, "end", None),
                        free_agent=free,
                    )
                )
    return Market(
        candidates=candidates, transfer_budget=transfer, wage_room=room, searched=searched
    )


def list_clubs(path: str | Path) -> list[dict[str, Any]]:
    """Every club in the save with its squad size, for "which club do you manage?".

    Works whatever database the save uses: every club in a career, standard or added by a
    database mod, is stored the same way.
    """
    try:
        import fmsave
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("fmsave is not installed. Run: uv add fmsave") from exc

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with fmsave.open(str(path)) as career_save:
            sizes: dict[int, int] = defaultdict(int)
            try:
                for p in career_save.players():
                    uid = getattr(p, "club_uid", None)
                    if uid is not None:
                        sizes[uid] += 1
                counted = True
            except Exception:  # noqa: BLE001 - still offer the names
                counted = False
            clubs = []
            for c in career_save.clubs():
                uid = club_id(c)
                name = getattr(c, "name", None) or getattr(c, "club_name", None)
                if uid is None or not name:
                    continue
                clubs.append({"uid": uid, "name": name, "players": sizes[uid] if counted else None})
    return clubs


def _fold(text: str) -> str:
    """Case- and accent-insensitive form, so "malmo" finds "Malmö FF"."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def search_clubs(clubs: list[dict[str, Any]], query: str, limit: int = 12) -> list[dict[str, Any]]:
    """Best matches first: exact name, then starts with, then contains; within each, the
    closest (shortest) name, then the bigger squad. So "bognor" lists Bognor Regis Town
    before Bognor Regis Town Women.

    Clubs with nobody registered (national teams, defunct clubs) are left out.
    """
    q = _fold(query.strip())
    if len(q) < 2:
        return []
    ranked = []
    for c in clubs:
        if c["players"] == 0:
            continue
        name = _fold(c["name"])
        if q not in name:
            continue
        rank = 0 if name == q else 1 if name.startswith(q) or f" {q}" in name else 2
        ranked.append((rank, len(name), -(c["players"] or 0), c["name"], c))
    ranked.sort(key=lambda r: r[:4])
    return [r[4] for r in ranked[:limit]]


def windows_documents() -> Path | None:
    """Where Windows really keeps Documents, even if the user moved it to another drive."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        # FOLDERID_Documents {FDD39AD0-238F-46AF-ADB4-6C85480369C7}
        folder_id = GUID(
            0xFDD39AD0,
            0x238F,
            0x46AF,
            (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7),
        )
        path_ptr = ctypes.c_wchar_p()
        shell32 = ctypes.windll.shell32
        if (
            shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(path_ptr))
            != 0
        ):
            return None
        try:
            return Path(path_ptr.value)
        finally:
            ctypes.windll.ole32.CoTaskMemFree(path_ptr)
    except Exception:  # noqa: BLE001 - fall back to the usual guesses
        return None


def save_folders(
    home: Path | None = None,
    env: dict[str, str] | None = None,
    documents: Path | None = None,
) -> list[tuple[Path, str]]:
    r"""Every FM saves folder we can find, with a label for the save list.

    Covers Steam, Epic and Game Pass, which all default to Documents\Sports Interactive;
    a Documents folder moved to another drive or into OneDrive; FM's cloud saves in
    AppData\Local; and macOS. Saves somewhere else entirely can be added in the app.
    """
    isolated = home is not None  # tests pass a fake home: don't look at this PC's real folders
    home = home or Path.home()
    if env is None:
        env = {} if isolated else dict(os.environ)
    if documents is None and not isolated:
        documents = windows_documents()
    roots = [d for d in (documents,) if d] + [home / "Documents", home / "OneDrive" / "Documents"]
    roots += [Path(p) / "Documents" for k, p in env.items() if k.startswith("OneDrive")]
    if sys.platform == "darwin":
        roots.append(home / "Library" / "Application Support")

    found: list[tuple[Path, str]] = []
    for root in dict.fromkeys(roots):
        si = root / "Sports Interactive"
        if si.is_dir():
            for game in sorted(si.glob("Football Manager*")):
                if (game / "games").is_dir():
                    found.append((game / "games", game.name))

    local = env.get("LOCALAPPDATA") or str(home / "AppData" / "Local")
    si_local = Path(local) / "Sports Interactive"
    if si_local.is_dir():
        for game in sorted(si_local.glob("Football Manager*")):
            for sub, label in (("cloud/games", f"{game.name} (cloud)"), ("games", game.name)):
                if (game / sub).is_dir():
                    found.append((game / sub, label))
    return found


def find_saves(
    home: Path | None = None, extra_folders: list[str] | tuple[str, ...] = ()
) -> list[dict[str, Any]]:
    """Saves newest first: FM's own save folders plus any folders the user added."""
    found = []
    folders = list(save_folders(home))
    folders += [(Path(f), Path(f).name or str(f)) for f in extra_folders if Path(f).is_dir()]
    seen: set[str] = set()
    for folder, label in folders:
        for f in [*folder.glob("*.fm"), *folder.glob("*/*.fm")]:  # also one subfolder down
            if str(f.resolve()).lower() in seen:
                continue
            seen.add(str(f.resolve()).lower())
            stat = f.stat()
            found.append(
                {
                    "path": str(f),
                    "name": f.stem,
                    "game": label,
                    "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="minutes"),
                    "size_mb": round(stat.st_size / 1_048_576, 1),
                    "is_backup": "backup" in f.stem.lower(),
                }
            )
    return sorted(found, key=lambda s: s["modified"], reverse=True)


def load_any(path: str | Path) -> Squad:
    path = Path(path)
    if path.suffix.lower() == ".json":
        return load_json(path)
    return load_save(path)


def dump_debug(path: str | Path, club_uid: int | None = None) -> dict[str, Any]:
    """What fmsave actually returns for the things the app depends on.

    Run this when the app disagrees with the game: it shows the raw mentoring groups (with
    the names fmsave stores *and* the names we get by looking the ids up), how players split
    into teams, and every loan involving the club.
    """
    import fmsave

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with fmsave.open(str(path)) as career_save:
            choice = resolve_club(career_save, club_uid)
            club_uid = choice.uid
            mine = list(career_save.players().where(club_uid=club_uid))
            by_uid = {p.uid: p for p in mine}

            teams: dict[Any, list[Any]] = defaultdict(list)
            for p in mine:
                teams[getattr(p, "team_id", None)].append(p)
            senior = first_team_id(
                [
                    (getattr(p, "team_id", None), getattr(p, "team_slot", None), p.ability.current)
                    for p in mine
                    if not is_loaned_out(p, club_uid)
                ]
            )

            groups: list[dict[str, Any]] = []
            try:
                rows = list(career_save.mentoring())
                groups_problem = None
            except Exception as exc:  # noqa: BLE001 - the dump must show what it can
                rows, groups_problem = [], f"{type(exc).__name__}: {exc}"
            for g in rows:
                uids = list(g.member_uids)
                groups.append(
                    {
                        "label": g.label,
                        "group_number": getattr(g, "group_number", None),
                        "team_id": getattr(g, "team_id", None),
                        "team_slot": getattr(g, "team_slot", None),
                        "club_uid": getattr(g, "club_uid", None),
                        "member_uids": uids,
                        "names_stored_in_save": list(getattr(g, "member_names", ()) or ()),
                        "names_from_player_ids": [
                            by_uid[u].name if u in by_uid else f"not in squad ({u})" for u in uids
                        ],
                        "used_by_app": senior is None or getattr(g, "team_id", senior) == senior,
                    }
                )

            loans = [
                {
                    "name": p.name,
                    "club_uid": p.club_uid,
                    "club_name": getattr(p, "club_name", None),
                    "team_id": getattr(p, "team_id", None),
                    "on_loan": getattr(p, "on_loan", None),
                    "loan_parent_club_uid": getattr(p, "loan_parent_club_uid", None),
                    "loan_end": getattr(p, "loan_end", None),
                }
                for p in career_save.players()
                if getattr(p, "on_loan", False)
                and club_uid in (p.club_uid, getattr(p, "loan_parent_club_uid", None))
            ]

            return {
                "fmsave_version": getattr(fmsave, "__version__", "?"),
                "club": choice.name,
                "club_uid": club_uid,
                "club_found_by": choice.how,
                "club_problem": choice.problem,
                "first_team_id_chosen_by_app": senior,
                "teams": {
                    str(team_id): {
                        "players": len(ps),
                        "median_ability": statistics.median(p.ability.current for p in ps),
                        "slots": sorted({str(getattr(p, "team_slot", None)) for p in ps}),
                        "example_players": [p.name for p in ps[:4]],
                    }
                    for team_id, ps in teams.items()
                },
                "mentoring_groups": groups,
                "mentoring_groups_problem": groups_problem,
                "loans": loans,
                "warnings": [str(w.message)[:300] for w in caught],
            }


def load_market_json(path: str | Path) -> Market:
    """A market saved as JSON: the sample squad's, or one from tests."""
    return Market.model_validate_json(Path(path).read_text(encoding="utf-8"))
