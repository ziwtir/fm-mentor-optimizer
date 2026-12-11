"""Command-line entry point.

fm-mentor-opt                               open the app in its own window
fm-mentor-opt analyze  path/to/career.fm   (or a .json squad file)
fm-mentor-opt market   path/to/career.fm  [--budget 12m] [--wage 35k]
fm-mentor-opt export   path/to/career.fm  -o my_squad.json  [--anonymize]
fm-mentor-opt debug    path/to/career.fm
fm-mentor-opt game-plan [--save path/to/career.fm]   (used by the in-game mod)
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

from . import __version__
from .adapter import anonymize, dump_debug, load_any, load_market, load_market_json, save_json
from .arrange import arrange
from .audit import AuditConfig, PlayerAudit, audit_squad
from .market import MAX_AGE, search_market, worth_considering
from .prospects import action_text, assess_prospects
from .report import build_report, left_out_reason, market_json, taken_out_of
from .solver import group_value, score_existing, solve
from .traits import risk_text, trait_risks


def _row(a: PlayerAudit, tag: str) -> str:
    p = a.player
    return (
        f"    {tag:<7}{p.name:<26}{p.age:>3}  {p.unit:<4}"
        f"quality {a.quality:5.1f}   influence {a.influence:4.2f}"
        + (f"   priority {a.mentee_priority:4.2f}" if tag == "Mentee" else "")
    )


def cmd_analyze(args: argparse.Namespace) -> int:
    squad = load_any(args.save)
    cfg = AuditConfig(max_mentee_age=args.max_mentee_age, min_mentor_age=args.min_mentor_age)
    report = audit_squad(squad, cfg)
    # The same plan the app shows: it keeps groups already set up, in FM's order and names.
    plan = solve(
        report,
        max_group_size=args.max_group_size,
        current=[g.member_uids for g in squad.mentoring_groups],
    )
    arranged = arrange(plan.groups, squad.mentoring_groups)
    plan = replace(plan, groups=arranged.groups)

    if args.json:
        full = build_report(
            squad,
            max_mentee_age=args.max_mentee_age,
            min_mentor_age=args.min_mentor_age,
            max_group_size=args.max_group_size,
        )
        print(json.dumps(full, indent=2))
        return 0

    line = "-" * 78
    print(f"\nFM Mentoring Optimizer v{__version__}  |  {report.club_name}")
    print(line)
    for note in squad.notes:
        print(f"Note: {note}")
    print(
        f"Squad {len(report.players)}  |  mentor candidates {len(report.with_role('mentor'))}"
        f"  |  mentees (<= {cfg.max_mentee_age}) {len(report.with_role('mentee'))}"
        f"  |  flagged {len(report.with_role('flagged'))}"
    )

    flagged = report.with_role("flagged")
    if flagged:
        print("\n[!] Influential players to keep OUT of mentoring groups")
        for a in sorted(flagged, key=lambda a: -a.influence):
            print(
                f"    {a.player.name} ({a.player.age}), influence {a.influence:.2f}: "
                + "; ".join(a.flags)
            )

    print("\nRecommended mentoring groups")
    if not plan.groups:
        print("    No valid groups: not enough good mentors or young players to mentor.")
    for g, name in zip(plan.groups, arranged.names, strict=True):
        head = f"{name} (already set up)" if name else "New group"
        print(f"\n  {head}   (value {group_value(g):+.2f})")
        for a in sorted(g, key=lambda a: (a.role != "mentor", -a.influence)):
            print(_row(a, "Mentor" if a.role == "mentor" else "Mentee"))

    taken_out = taken_out_of(squad, report.by_uid())
    why = {a.uid: left_out_reason(a, plan.groups, taken_out) for a in plan.unassigned_mentees}
    no_help = [a.player.name for a in plan.unassigned_mentees if not why[a.uid]]
    if no_help:
        print(f"\n  Not placed (no group would help them): {', '.join(no_help)}")
    for a in plan.unassigned_mentees:
        if why[a.uid]:
            print(f"  Not placed: {a.player.name}. {why[a.uid]}")

    slips = [r for g in plan.groups for r in trait_risks(g)]
    if slips:
        print("\n[!] May slip")
        for r in slips:
            print(f"    {risk_text(r)}")

    prospects = assess_prospects(squad, report, plan, cfg, args.max_group_size)
    if prospects:
        promote = [x for x in prospects if x.verdict == "promote"]
        print("\nWorth promoting from your youth and reserve teams")
        if not promote:
            print("    Nobody: no youth player would gain enough from a group right now.")
        for x in promote:
            o = x.placement
            print(
                f"    {x.player.name} ({x.player.age}), personality {x.audit.quality:.1f}, "
                f"group level {x.audit.quality + o.lift:.1f}: {action_text(x, plan, arranged.refs)}"
            )
        fine = [x.player.name for x in prospects if x.verdict == "fine"]
        if fine:
            print(f"    Fine where they are (strong personality): {', '.join(fine)}")
        skip = [x.player.name for x in prospects if x.verdict == "skip"]
        if skip:
            print(f"    Not worth moving up: {', '.join(skip)}")

    if squad.mentoring_groups:
        current = score_existing(report, [g.member_uids for g in squad.mentoring_groups])
        print(f"\nYour current groups score {current:+.2f}  ->  recommended {plan.score:+.2f}")
        out = sum(1 for a in plan.unassigned_mentees if why[a.uid])
        if out:
            who = "youngster is" if out == 1 else "youngsters are"
            print(f"  {out} {who} left out to protect their Professionalism or Determination.")
        lookup = report.by_uid()
        for g in squad.mentoring_groups:
            bad = [
                lookup[u].player.name
                for u in g.member_uids
                if u in lookup and lookup[u].role == "flagged"
            ]
            if bad:
                print(f"    [!] '{g.label}' currently contains flagged player(s): {', '.join(bad)}")
    else:
        print(f"\nRecommended plan score {plan.score:+.2f}  (no mentoring groups set up in save)")

    unread = [a for a in report.players if a.player.personality is None]
    if unread:
        print(
            f"\nNote: {len(unread)} player(s) had unreadable hidden personality; "
            "scored on determination only."
        )
    print()
    return 0


def money(text: str) -> int:
    """'12m', '35k' or '12000000' as a whole number."""
    t = text.strip().lower().replace(",", "")
    scale = {"m": 1_000_000, "k": 1_000}.get(t[-1:], 1)
    try:
        return round(float(t[:-1] if scale > 1 else t) * scale)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an amount: {text!r} (try 12m or 35k)") from None


def _short(n: int | None) -> str:
    if n is None:
        return "?"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}m"
    return f"{n / 1_000:.0f}k" if n >= 1_000 else str(n)


def cmd_market(args: argparse.Namespace) -> int:
    squad = load_any(args.save)
    cfg = AuditConfig(max_mentee_age=args.max_mentee_age, min_mentor_age=args.min_mentor_age)
    if args.market:
        market = load_market_json(args.market)
    elif args.save.suffix.lower() == ".json":
        raise ValueError("A .json squad has no transfer market. Pass --market file.json too.")
    elif squad.club_uid is None:
        raise ValueError("Couldn't tell which club is yours in this save.")
    else:
        market = load_market(
            args.save,
            squad.club_uid,
            cfg.min_mentor_age,
            MAX_AGE,
            keep=lambda p: worth_considering(p, cfg),
        )
    transfer = args.budget if args.budget is not None else market.transfer_budget
    wage = args.wage if args.wage is not None else market.wage_room
    if args.no_limit:
        transfer = wage = None
    result = search_market(squad, market, cfg, transfer_budget=transfer, wage_budget=wage)

    if args.json:
        print(json.dumps(market_json(result), indent=2))
        return 0
    limit = (
        "no limit"
        if transfer is None and wage is None
        else (
            f"budget {_short(transfer) if transfer is not None else 'no limit'}, "
            f"wages {_short(wage) + ' a week' if wage is not None else 'no limit'}"
        )
    )
    print(f"\nSign a mentor  |  {squad.club_name}  |  {limit}")
    print("-" * 78)
    print(
        f"Checked {result.searched:,} players: {result.suitable} could mentor, "
        f"{result.affordable} within budget and reach."
    )
    if not result.signings:
        print("    Nobody within budget would improve your groups.")
    for s in result.signings:
        c = s.candidate
        where = "free agent" if c.free_agent else c.club_name or "unknown club"
        mentees = ", ".join(a.player.name for a in s.mentees) or "-"
        tag = "  [best value]" if s.best_value else ""
        print(
            f"\n  {s.player.name} ({s.player.age}, {s.player.unit}, {where}){tag}\n"
            f"    personality {s.audit.quality:.1f}, value {_short(c.fee)}, "
            f"wage {_short(c.wage)}/wk, plan {result.base_score:+.2f} -> "
            f"{result.base_score + s.gain:+.2f}\n"
            f"    would mentor: {mentees}"
        )
    print("\nValues are transfer values; clubs usually ask more. Wages are current wages.\n")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    squad = load_any(args.save)
    if args.anonymize:
        squad = anonymize(squad)
    save_json(squad, args.output)
    print(
        f"Wrote {len(squad.players)} players and {len(squad.mentoring_groups)} groups "
        f"to {args.output}"
    )
    return 0


def cmd_debug(args: argparse.Namespace) -> int:
    print(json.dumps(dump_debug(args.save), indent=2, default=str))
    return 0


def cmd_game_plan(args: argparse.Namespace) -> int:
    """Always prints one line of JSON: the in-game mod reads it."""
    from .desktop import app_data_dir
    from .game_plan import (
        default_folders,
        find_save_by_name,
        latest_save,
        make_game_plan,
        wait_for_save,
    )
    from .settings import Settings

    out_dir = args.out or app_data_dir()
    prefs = Settings(app_data_dir() / "settings.json")
    try:
        save = args.save
        folders = default_folders(prefs.extra_folders)
        if save is None and args.save_name:  # the mod knows which save is loaded
            save = find_save_by_name(folders, args.save_name)
            if save is None:
                raise FileNotFoundError(
                    f'Couldn\'t find "{args.save_name}" in your saves folders. If you keep saves '
                    "somewhere else, add that folder in the FM Mentoring Optimizer app."
                )
        if save is None:
            save = latest_save(folders)
            if save is None:
                raise FileNotFoundError(
                    "Couldn't find any FM saves. Save your game, or add your saves folder "
                    "in the FM Mentoring Optimizer app."
                )
        settings = {
            "max_mentee_age": args.max_mentee_age,
            "min_mentor_age": args.min_mentor_age,
        }
        if args.saved_after:
            wait_for_save(Path(save), args.saved_after)
        # A club picked by hand in the app for this save (lower-league databases need it).
        plan, path = make_game_plan(Path(save), Path(out_dir), settings, prefs.club_for(save))
    except Exception as exc:  # noqa: BLE001 - reported to the mod, which shows it in game
        print(json.dumps({"ok": False, "error": str(exc) or type(exc).__name__}))
        return 1
    print(
        json.dumps(
            {
                "ok": True,
                "save": plan["save"],
                "saved_at": plan["saved_at"],
                "club": plan["club"],
                "groups": len(plan["groups"]),
                "plan": str(path),
            }
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fm-mentor-opt",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    analyze = sub.add_parser("analyze", help="audit the squad and recommend mentoring groups")
    analyze.add_argument("save", type=Path, help=".fm save or .json squad file")
    analyze.add_argument("--max-mentee-age", type=int, default=21)
    analyze.add_argument("--min-mentor-age", type=int, default=24)
    analyze.add_argument("--max-group-size", type=int, default=3, help="FM27 allows 3")
    analyze.add_argument("--json", action="store_true", help="print machine-readable JSON")
    analyze.set_defaults(func=cmd_analyze)

    mk = sub.add_parser("market", help="find a mentor to sign, within your budget")
    mk.add_argument("save", type=Path, help=".fm save (or a .json squad with --market)")
    mk.add_argument("--budget", type=money, help="transfer budget, e.g. 12m (default: the save's)")
    mk.add_argument("--wage", type=money, help="weekly wage room, e.g. 35k (default: the save's)")
    mk.add_argument("--no-limit", action="store_true", help="ignore budgets")
    mk.add_argument("--market", type=Path, help="market JSON file instead of reading the save")
    mk.add_argument("--max-mentee-age", type=int, default=21)
    mk.add_argument("--min-mentor-age", type=int, default=24)
    mk.add_argument("--json", action="store_true", help="print machine-readable JSON")
    mk.set_defaults(func=cmd_market)

    export = sub.add_parser("export", help="save the squad as JSON (for tests or sharing)")
    export.add_argument("save", type=Path)
    export.add_argument("-o", "--output", type=Path, default=Path("my_squad.json"))
    export.add_argument("--anonymize", action="store_true", help="replace names and ids")
    export.set_defaults(func=cmd_export)

    debug = sub.add_parser("debug", help="show raw fmsave fields for one player")
    debug.add_argument("save", type=Path)
    debug.set_defaults(func=cmd_debug)

    game = sub.add_parser("game-plan", help="write the plan for the in-game mod (used by the mod)")
    game.add_argument("--save", type=Path, help="default: your most recent save")
    game.add_argument(
        "--save-name", help="file name of the loaded save; found in the saves folders"
    )
    game.add_argument(
        "--saved-after", type=float, help="unix time of a save just made: wait for it to be written"
    )
    game.add_argument("--out", type=Path, help="folder for game-plan.json")
    game.add_argument("--max-mentee-age", type=int, default=21)
    game.add_argument("--min-mentor-age", type=int, default=24)
    game.set_defaults(func=cmd_game_plan)

    ui = sub.add_parser("ui", help="open the app in its own window (the default)")
    ui.add_argument("--port", type=int, default=8765)
    where = ui.add_mutually_exclusive_group()
    where.add_argument("--browser", action="store_true", help="open in a normal browser tab")
    where.add_argument("--no-window", action="store_true", help="only run the server")
    ui.set_defaults(func=cmd_ui)
    return parser


def cmd_ui(args: argparse.Namespace) -> int:
    from .desktop import run_app

    run_app(
        port=args.port, mode="browser" if args.browser else "none" if args.no_window else "window"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    args = build_parser().parse_args(argv or ["ui"])
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
