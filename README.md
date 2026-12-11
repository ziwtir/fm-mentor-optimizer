# FM Mentoring Optimizer

**Better mentoring groups for Football Manager 27, straight from your save.** It finds the senior players whose habits you don't want rubbing off on your youngsters, then builds mentoring groups that give every prospect a role model with a better personality than their own.

![Recommended groups for a sample squad](docs/results.png)

## For players

1. Download `FM-Mentor-Optimizer-windows.zip` from the [latest release](../../releases/latest) and extract it (right-click → Extract All).
2. Open the extracted folder and double-click `FM-Mentor-Optimizer.exe`. Keep the files next to it; the app needs them. The app opens in its own window and lists your FM27 saves automatically. It works with Steam, Epic and Game Pass, finds saves in a Documents folder you've moved to another drive or OneDrive, and FM cloud saves. Keep saves somewhere else? Click **Add its folder** once and the app remembers it.
3. Pick a save. Work through the **To do in FM** checklist in the game's mentoring screen. Save in FM and the app reloads, ticking off the steps you've done.

**Game time, at a glance.** Next to each player in the plan are this season's starts (with substitute appearances in brackets), minutes, average rating and morale. A mentee who has played under 15% of the minutes of your most-used player is marked **barely playing** in amber, so you can see who needs more football or a loan as well as a mentor. The app starts judging this once your most-used player has 450 minutes, so the first weeks of a season don't flag everyone. Click any name for the full picture: his personality attributes, why he has the say he has in the dressing room, this season's numbers, his morale and any playing-time promise you've made him. **Copy plan** puts the groups on your clipboard as text, for a note or a forum post.

![A player's details next to the plan](docs/player.png)

**Squad map.** Every first-team player plotted by personality against say in the dressing room. Good mentors sit top right; the players to keep away from your youngsters sit bottom right. Click a dot for that player's details.

![Squad map for the sample squad](docs/squad-map.png)

**Worth promoting.** FM only mentors first-team players, so a youth player has to move up to join a group. The app also looks at your U18, U21 and reserve players and tells you which ones a group would really help, and where to put them (a new group with a spare mentor, or a place in one of the recommended groups). Youngsters who already have a strong personality, or are close to their potential, are left where they are, so you only move up the ones who need it.

**Sign a mentor.** Not enough good role models in your squad? Open the **Sign a mentor** tab and click **Search the market** and the app checks every player in your save for a senior pro whose personality would improve your groups. It starts from the transfer budget and wage room in your save (you can type your own, like `12m` or `35k`), skips players far more famous than anyone at your club, and shows the best options with who each one would mentor, his transfer value and current wage. The cheapest option that still gets most of the benefit is marked **Best value**. The fee shown is the transfer value, and clubs usually ask for more. This shows hidden personalities for players you haven't scouted, so if you play an online career with friends, check your group's rules first.

![Sign a mentor for the sample squad](docs/market.png)

**Three looks.** Pick **Graphite** (dark, the default), **Home kit** (dark teal and mustard) or **Pitch by day** (light) from **Theme** at the bottom of the page. It changes at once and the app remembers it.

**Using a lower-league or custom database, or a created club?** If the app can't tell which club is yours, it asks you to pick it from a search box and remembers it for that save. Some saves, online ones especially, name two different clubs as yours (the save reader then stops with "the first human manager's contract names club uid ..."). The app uses the only one of those clubs with a squad, and asks you when both have one. **Not your club?** next to the club name lets you correct it. In those saves the save reader can't read your current mentoring groups either, so the plan works out the best groups from scratch and the To do list can't tick off groups you've already set up.

**See if it's working.** Every time you open a save, the app quietly notes each first-team player's personality. Keep the app open while you play: whenever FM saves your career, the app reloads it by itself (there's also a **Reload save** button). A few in-game months later, the **Progress** tab shows who improved, group by group, next to the youngsters who weren't mentored, so you can tell whether mentoring made the difference.

![Progress tab for the sample squad](docs/progress.png)

The app reads a copy of your save and never changes it. Nothing is uploaded anywhere: it runs entirely on your computer. Close the window to quit.

Windows may show "Windows protected your PC" the first time, because the app isn't code-signed. Click **More info**, then **Run anyway**. A few antivirus engines that guess from a file's packaging rather than its behaviour flag Python apps like this one; Microsoft Defender and the other major engines don't. The app is built from this repository's code by GitHub Actions, so you can check exactly what's in it, or run it from source with `uv run fm-mentor-opt`.

![Start screen listing saves](docs/start.png)

## For developers

Needs [uv](https://docs.astral.sh/uv/).

```powershell
uv sync
uv run fm-mentor-opt                                  # open the app in its own window
uv run fm-mentor-opt ui --browser                     # ...or in a normal browser tab
uv run pytest                                         # 349 tests, no real save file needed
uv run fm-mentor-opt analyze save.fm                  # same analysis in the terminal
uv run fm-mentor-opt analyze save.fm --json           # full analysis as JSON
uv run fm-mentor-opt market save.fm --budget 12m --wage 35k     # find a mentor to sign
uv run fm-mentor-opt export save.fm -o squad.json --anonymize   # shareable test data
uv run fm-mentor-opt debug save.fm                    # raw fields, if something looks wrong
powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1  # build the Windows app (zip)
```

Pushing a tag like `v0.3.0` builds the app on GitHub Actions and attaches the zip to a release.

On Windows the app opens in a native window (pywebview with Microsoft's WebView2, which ships with Windows 10/11). If that can't start, it falls back to an Edge or Chrome app-mode window, and the page sends a heartbeat so the app still quits when you close it. The project is pinned to Python 3.13 (`.python-version`) for pywebview's Windows support. Saves are read with [fmsave](https://github.com/rhiever/fmsave) by Randal S. Olson (MIT licence). The three themes use the fonts [Figtree](https://github.com/erikdkennedy/figtree), [Bricolage Grotesque](https://github.com/ateliertriay/bricolage) and [Rubik](https://github.com/googlefonts/rubik), taken from [google/fonts](https://github.com/google/fonts) and shipped inside the app under the SIL Open Font License (each licence sits beside its font in `static/fonts`). The app runs on Python's built-in HTTP server, bound to `127.0.0.1` only, with one page, its style, script and font files, and a small JSON API, so there are no web dependencies to install or package.

## How it works

**1. Audit.** Every player gets three scores:

| Score | Range | Built from |
|---|---|---|
| Personality quality | 1–20 | Determination 25%, Professionalism 30%, Ambition 15%, Pressure 10%, Temperament 10%, Sportsmanship 10%, minus a penalty for high Controversy |
| Influence | 0–1 | Age 30%, squad status 25%, reputation rank in squad 20%, Leadership 15%, years at club 10% |
| Mentee priority | 0–1 | Potential minus current ability 40%, youth 30%, room to improve personality 30% |

Only first-team players go into groups: youth and reserve teams and players out on loan are left out, as in the game. Youth and reserve players up to the mentee age are checked separately for **Worth promoting**: each is scored with the same model against the recommended groups and any spare mentor, and recommended only if the gain is large (promoting costs them youth-team football), there's a place for them, and their personality isn't already strong (14+) or their potential nearly reached. Influential senior players with weak personalities are **flagged** and kept out of groups. The plan starts from the groups already in your save and only suggests changing one when that's clearly better, so it doesn't reshuffle every time you reload. Groups you already have are marked **Already set up** and listed under the names FM shows (your own label, or "Mentoring Group 8"), in FM's order; the plan's other groups are listed as **New group**, so a step never says "Group 8" for something that isn't FM's Mentoring Group 8. Setting the groups up one at a time doesn't change the plan halfway: it only rewards keeping a group exactly as it is, never a pair from a group it tells you to break up. Good-personality, influential players aged 24+ are mentor candidates; players 21 and under are mentees.

**Sign a mentor** uses the same model. Every player at another club (or without one) aged 24–34, at a club of the same kind as yours (men's or women's; free agents go by their past clubs), with a good personality and no red flags is a candidate if he's within budget and no more than 15% above your most famous player's reputation. His influence is estimated as for anyone else, with no time at the club yet and the squad status his ability would earn him. Each candidate is scored by how much he'd improve the current plan, and the best few dozen are then run through the full solver: his value is the plan's score with him minus without him. So a great personality adds nothing to a squad that's already well covered, and a lot where youngsters are left without a good mentor.

**2. Optimize.** A group passes on the influence-weighted average personality of its members (influence squared, so the hierarchy dominates). Each mentee gains `priority x (group signal - own quality)`, with a 10% bonus when a mentor plays in the same unit. The solver:

1. tries every possible number of groups, and also starts from the best groups of three,
2. seeds each with the best available mentor and places mentees greedily,
3. repairs groups that are short of FM27's three players,
4. runs a local search (moves and swaps of mentees and mentors, a spare mentor in a youngster's place, opening a new group around a spare mentor, and handing a group to a spare mentor so the one it frees can start another) until no change helps,

and keeps the best plan. Results are deterministic.

**The plan sticks.** The app remembers each save's last plan and keeps to it on the next visit unless something clearly better comes along, the same way it keeps groups already set up in FM. The To do card says how many groups were set up last time, names anyone from that plan who has left, been flagged or aged out, names anyone who has joined the plan, and says how many groups are new or changed. The plan is kept beside the check-ins, in a `plans` folder for each club.

**Traits that may slip.** On a single trait, a group's level is worked out the same way as its personality level. A youngster whose Professionalism, Determination or Ambition is 2 or more above his group's level gets a warning, because that trait may slip ("Theo Marin's Ambition (18) is well above his group's (15), so it may slip."). The solver never places a youngster where his Professionalism or Determination would be: those two matter most, so it would rather move him or leave him out. When that breaks up a group already set up in FM, the group and the youngster both say why. When a mentor's hidden personality can't be read, only Determination is checked, because the group's level would otherwise come from the youngsters alone.

## Assumptions and limitations

- **SI does not publish the mentoring formula.** The weights above are this project's model, based on community testing (influential, older players pass on more; large groups dilute the effect). They are all in `AuditConfig` so you can change them.
- **FM's real team hierarchy isn't stored in the save**, so influence is estimated from the things the hierarchy is built from.
- Local search finds a very good plan, not a proven optimum. An exact integer-programming formulation is on the roadmap.
- Progress compares youngsters in a group with those who aren't, because personalities also change with age, coaches and the dressing room. It's a fair comparison, not proof, and small squads make the averages jumpy. It uses every check-in in the period to work out how long each youngster spent with each mentor, assuming the groups seen at a check-in were set up right after the previous one (which is what happens when you follow the plan). Keeping the app open while you play makes check-ins frequent, so this stays accurate. Each save file has its own check-ins, so a test copy or FM's backup never gets compared with your real career. Check-ins are kept in `%LOCALAPPDATA%\FM-Mentor-Optimizer\history` on your PC.
- If fmsave can't decode a player's hidden personality (e.g. after an FM patch), that player is scored on Determination alone and the output says so.
- Game time (this season's starts, bench appearances, minutes and rating), morale and playing-time promises are read when the save has them, but never change the plan. Game time is read in the background after the plan appears, from the copy already open, so opening a big save isn't slower. Only one save is held in memory at a time.

## Project layout

```
src/fm_mentor_opt/
  models.py    our own Pydantic models (the rest of the code never touches fmsave)
  adapter.py   .fm save / JSON -> models
  audit.py     quality, influence, mentee priority, flags
  solver.py    group scoring + optimizer
  prospects.py which youth players are worth promoting for mentoring
  market.py    which players from other clubs would improve the groups, within budget
  report.py    one JSON analysis shared by the UI and --json
  history.py   check-ins: a small JSON record per club per in-game date
  progress.py  compares two check-ins, mentored youngsters vs the rest
  web.py       local server + JSON API (standard library only)
  desktop.py   native app window, fallbacks, single instance, quit on close
  settings.py  remembered extra save folders, clubs picked by hand, and the theme
  static/      the app's page, no build step: index.html, css/ (tokens.css holds the three
               themes' colours and fonts, base.css the styles), js/ (one file per screen,
               loaded in order), fonts/ (with their licences)
  cli.py       command-line interface; no arguments opens the app
tests/         pytest suite, including real HTTP tests against the server
  test_real_reader.py  the app against the real fmsave, on tiny synthetic saves
                       from fmsave's own test suite (tests/data, MIT licence)
```

## Roadmap

- [x] Local app with save discovery, drag-and-drop and live settings
- [ ] Exact solver (integer programming) to benchmark the heuristic
- [x] Track personality changes across saves to measure what mentoring actually did
