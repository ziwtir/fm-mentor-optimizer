"""Squad personality audit.

Scores each player on three things:

- quality (1-20): how good a personality they would pass on in a mentoring group.
- influence (0-1): how strongly they pass it on. FM's real team hierarchy is not stored
  in the save, so we approximate it from age, squad status, reputation, leadership and
  time at the club (the same things the hierarchy is built from in-game).
- mentee_priority (0-1): how much a young player stands to gain from mentoring.

These weights are this project's assumptions, based on community testing; SI does not
publish the formula. They are all in AuditConfig so you can tune them.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import Player, Squad


@dataclass(frozen=True)
class AuditConfig:
    max_mentee_age: int = 21
    min_mentor_age: int = 24
    min_mentor_quality: float = 13.0
    min_mentor_influence: float = 0.35
    toxic_influence: float = 0.45
    toxic_quality: float = 11.0
    toxic_trait: int = 7  # professionalism or determination at or below this is a red flag
    toxic_controversy: int = 15
    # What a mentor passes on. Determination is a visible attribute, the rest are hidden.
    quality_weights: dict[str, float] = field(
        default_factory=lambda: {
            "determination": 0.25,
            "professionalism": 0.30,
            "ambition": 0.15,
            "pressure": 0.10,
            "temperament": 0.10,
            "sportsmanship": 0.10,
        }
    )


@dataclass
class PlayerAudit:
    player: Player
    quality: float
    influence: float
    mentee_priority: float
    role: str  # "mentor", "mentee", "flagged" or "other"
    flags: list[str] = field(default_factory=list)

    @property
    def uid(self) -> int:
        return self.player.uid


@dataclass
class AuditReport:
    club_name: str
    players: list[PlayerAudit]
    config: AuditConfig

    def with_role(self, role: str) -> list[PlayerAudit]:
        return [a for a in self.players if a.role == role]

    def by_uid(self) -> dict[int, PlayerAudit]:
        return {a.uid: a for a in self.players}


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def personality_quality(p: Player, cfg: AuditConfig) -> float:
    if p.personality is None:
        return float(p.determination)  # best we can do without hidden attributes
    values = p.personality.model_dump() | {"determination": p.determination}
    score = sum(w * values[k] for k, w in cfg.quality_weights.items()) / sum(
        cfg.quality_weights.values()
    )
    score -= 0.15 * max(0, p.personality.controversy - 10)  # stirs up the dressing room
    return round(_clamp(score, 1.0, 20.0), 2)


_STATUS_WEIGHTS = (  # checked in order, by substring of fmsave's label_text
    ("key", 1.0),
    ("first_choice", 0.85),
    ("regular", 0.8),
    ("first_team", 0.8),
    ("rotation", 0.55),
    ("squad", 0.55),
    ("cup", 0.5),
    ("impact", 0.45),
    ("backup", 0.35),
    ("emergency", 0.2),
    ("hot_prospect", 0.15),
    ("breakthrough", 0.1),
    ("prospect", 0.1),
    ("youngster", 0.05),
)


def status_weight(status: str | None) -> float:
    if not status:
        return 0.5
    for key, weight in _STATUS_WEIGHTS:
        if key in status:
            return weight
    return 0.5


def _percentiles(values: list[float]) -> list[float]:
    if len(values) < 2:
        return [0.5] * len(values)
    ordered = sorted(values)
    return [sum(v > o for o in ordered) / (len(values) - 1) for v in values]


# How much each thing counts towards a player's say in the dressing room. Sums to 1.
INFLUENCE_WEIGHTS = {
    "age": 0.30,
    "squad_status": 0.25,
    "reputation": 0.20,
    "leadership": 0.15,
    "time_at_club": 0.10,
}


def influence_parts(players: list[Player]) -> list[dict[str, float]]:
    """Each player's standing on every influence factor, 0-1, before weighting.

    Reputation is a percentile within the squad, so it depends on who else is in it.
    """
    rep_pct = _percentiles([p.reputation for p in players])
    return [
        {
            "age": _clamp((p.age - 18) / 12),  # 18 -> 0, 30+ -> 1
            "squad_status": status_weight(p.squad_status),
            "reputation": rep,
            "leadership": p.leadership / 20,
            "time_at_club": 0.3 if p.years_at_club is None else _clamp(p.years_at_club / 5),
        }
        for p, rep in zip(players, rep_pct, strict=True)
    ]


def influence_scores(players: list[Player]) -> list[float]:
    return [
        round(sum(INFLUENCE_WEIGHTS[k] * v for k, v in parts.items()), 3)
        for parts in influence_parts(players)
    ]


def mentee_priority(p: Player, quality: float, cfg: AuditConfig) -> float:
    if p.age > cfg.max_mentee_age:
        return 0.0
    youth = _clamp((cfg.max_mentee_age + 1 - p.age) / (cfg.max_mentee_age + 1 - 15))
    if p.potential_ability is not None:
        upside = _clamp((p.potential_ability - p.current_ability) / 60)
    else:
        upside = 0.5
    headroom = _clamp((20 - quality) / 10)
    return round(0.4 * upside + 0.3 * youth + 0.3 * headroom, 3)


def personality_red_flags(p: Player, quality: float, cfg: AuditConfig) -> list[str]:
    flags = []
    if quality < cfg.toxic_quality:
        flags.append(f"weak personality ({quality:.1f}/20)")
    if p.determination <= cfg.toxic_trait:
        flags.append(f"low determination ({p.determination})")
    if p.personality is not None:
        if p.personality.professionalism <= cfg.toxic_trait:
            flags.append(f"low professionalism ({p.personality.professionalism})")
        if p.personality.controversy >= cfg.toxic_controversy:
            flags.append(f"high controversy ({p.personality.controversy})")
    return flags


def audit_squad(squad: Squad, cfg: AuditConfig | None = None) -> AuditReport:
    cfg = cfg or AuditConfig()
    influences = influence_scores(squad.players)
    audits: list[PlayerAudit] = []

    for p, influence in zip(squad.players, influences, strict=True):
        quality = personality_quality(p, cfg)
        flags: list[str] = []
        if p.personality is None:
            flags.append("hidden personality not readable; using determination only")

        red_flags = personality_red_flags(p, quality, cfg)

        if influence >= cfg.toxic_influence and red_flags and p.age > cfg.max_mentee_age:
            role = "flagged"
            flags = red_flags + flags
        elif (
            p.age >= cfg.min_mentor_age
            and quality >= cfg.min_mentor_quality
            and influence >= cfg.min_mentor_influence
            and not red_flags
        ):
            role = "mentor"
        elif p.age <= cfg.max_mentee_age:
            role = "mentee"
            flags = red_flags + flags
        else:
            role = "other"

        audits.append(
            PlayerAudit(
                player=p,
                quality=quality,
                influence=influence,
                mentee_priority=mentee_priority(p, quality, cfg),
                role=role,
                flags=flags,
            )
        )

    return AuditReport(club_name=squad.club_name, players=audits, config=cfg)
