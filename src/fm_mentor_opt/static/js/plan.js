/* ---------------- settings ---------------- */
let timer;
for (const id of ["max_mentee_age", "min_mentor_age"]) {
  $(id).addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const el = $(id);
      if (!el.checkValidity() || el.value === "") return;
      $("busy").hidden = false;
      try {
        report = await api("/api/analyze", settingsBody());
        render(false);
        if (market.shown) searchMarket();
      } catch (e) {
        $("busy").textContent = e.message;
        setTimeout(() => { $("busy").hidden = true; $("busy").textContent = "Updating…"; }, 2500);
        return;
      }
      $("busy").hidden = true;
    }, 350);
  });
}

/* ---------------- views ---------------- */
const VIEWS = ["plan", "map", "progress", "market", "squad"];
function setView(v) {
  for (const name of VIEWS) {
    const on = v === name;
    $(`${name}-view`).hidden = !on;
    $(`tab-${name}`).setAttribute("aria-selected", on);
    $(`tab-${name}`).tabIndex = on ? 0 : -1;
  }
}
for (const name of VIEWS) $(`tab-${name}`).onclick = () => setView(name);
$("tablist").addEventListener("keydown", (e) => {
  const keys = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 };
  if (!(e.key in keys) && e.key !== "Home" && e.key !== "End") return;
  e.preventDefault();
  const at = VIEWS.findIndex((n) => $(`tab-${n}`).getAttribute("aria-selected") === "true");
  const next = e.key === "Home" ? 0 : e.key === "End" ? VIEWS.length - 1 : (at + keys[e.key] + VIEWS.length) % VIEWS.length;
  setView(VIEWS[next]);
  $(`tab-${VIEWS[next]}`).focus();
});

/* ---------------- results ---------------- */
let lookup = new Map();  // uid -> player JSON (squad and youth), for the player panel

function render(animate) {
  const r = report, c = r.counts;
  lookup = new Map();
  for (const p of r.squad) lookup.set(p.uid, p);
  const pr = r.prospects || { promote: [], fine: [], skip: [] };
  for (const p of [...pr.promote, ...pr.fine, ...pr.skip]) if (!lookup.has(p.uid)) lookup.set(p.uid, { ...p, youth: true });

  $("club").textContent = r.club;
  $("change-club").hidden = !(r.club_picked || r.club_guessed);
  const flaggedText = c.flagged === 1 ? "1 shouldn’t be near them" : `${c.flagged} shouldn’t be near them`;
  $("summary").textContent = `${c.players} first-team players. ${c.mentees} are young enough to mentor, ${c.mentors} would make good mentors, and ${c.flagged ? flaggedText : "nobody needs keeping away"}.`;
  const lo = r.left_out || {}, skipped = [];
  if (lo.other_teams) skipped.push(`${lo.other_teams} youth and reserve players`);
  if (lo.loaned_out) skipped.push(`${lo.loaned_out} out on loan`);
  const date = r.game_date ? `, ${dateText(r.game_date)}` : "";
  $("source").textContent = (r.source ? `From ${r.source}${date}. ` : "") + (skipped.length ? `Left out ${skipped.join(" and ")}, because FM only lets the first team take part.` : "");
  for (const k of ["max_mentee_age", "min_mentor_age"]) $(k).value = r.settings[k];
  $("notes").hidden = !r.notes.length;
  $("notes").innerHTML = r.notes.map((n) => `<p>${esc(n)}</p>`).join("");
  $("reload").hidden = !r.reloadable;

  renderTiles(r);
  renderTodo(r);
  renderGroups(r);
  renderKeepout(r);
  renderProspects(r);
  renderCurrent(r);
  renderMap(r);
  renderSquad(r);
  renderProgress(r);
  if (openUid != null) lookup.has(openUid) ? openPlayer(openUid, false) : closePanel();
  watchExtras();
}

function renderTiles(r) {
  const cur = r.coverage.current, rec = r.coverage.recommended, n = r.counts.mentees;
  const mentees = r.squad.filter((p) => p.role === "mentee");
  const barely = mentees.filter((p) => p.playing === "barely").length;
  let gameTime;
  if (!mentees.length) gameTime = `<span>Game time</span><b class="mutedtxt" style="font-size:1.2rem">No mentees to check</b>`;
  else if (r.extras_pending) gameTime = `<span>Game time</span><b class="mutedtxt" style="font-size:1.2rem">Reading game time…</b>`;
  else if (!mentees.some((p) => p.game_time)) gameTime = `<span>Game time</span><b class="mutedtxt" style="font-size:1.2rem">Not in this save</b>`;
  else if (!r.season_started) gameTime = `<span>Game time</span><b class="mutedtxt" style="font-size:1.2rem">Too early in the season</b>`;
  else gameTime = `<span>Mentees barely playing</span><b class="${barely ? "warn" : "good"}">${barely} of ${mentees.length}</b>`;
  $("tiles").innerHTML = `
    <div class="tile"><span>Youngsters in a group</span><b>${cur ? `${cur.mentored} <span class="arrow">→</span> ` : ""}<span class="good">${rec.mentored}</span><span class="arrow" style="font-size:1rem"> of ${n}</span></b>${r.held_out ? `<small class="mutedtxt">${r.held_out} left out to protect their Professionalism or Determination</small>` : ""}</div>
    <div class="tile"><span>Effect on their personality</span><b>${cur ? `<span title="${signed(cur.avg_lift)} on average">${boost(cur.avg_lift).word}</span> <span class="arrow">→</span> ` : ""}<span class="good" title="${signed(rec.avg_lift)} on average">${boost(rec.avg_lift).word}</span></b></div>
    <div class="tile"><span>Keep out of mentoring</span><b class="${r.flagged.length ? "bad" : "good"}">${r.flagged.length ? `${r.flagged.length} player${r.flagged.length === 1 ? "" : "s"}` : "Nobody"}</b></div>
    <div class="tile">${gameTime}</div>`;
}

function renderTodo(r) {
  const key = (ids) => [...ids].sort((a, b) => a - b).join(",");
  const planned = new Set(r.groups.map((g) => key(g.members.map((m) => m.uid))));
  const flagged = new Set(r.flagged.map((p) => p.uid));
  const breakUp = r.current_groups.filter((g) => g.members.length && !planned.has(key(g.members.map((m) => m.uid))));
  const out = [...new Set(r.current_groups.flatMap((g) => g.members.filter((m) => flagged.has(m.uid)).map((m) => m.name)))];
  const steps = [];
  if (out.length) steps.push({ done: false, html: `<b>Take ${esc(nameList(out))} out of mentoring.</b> ${out.length === 1 ? "He drags" : "They drag"} youngsters’ personalities down.` });
  for (const g of breakUp) steps.push({ done: false, html: `<b>Break up ${esc(g.label)}</b> (${esc(nameList(g.members.map((m) => m.name)))}).` });
  r.groups.forEach((g, i) => {
    const mentors = g.members.filter((m) => m.role === "mentor").map((m) => m.name);
    const mentees = g.members.filter((m) => m.role !== "mentor").map((m) => m.name);
    steps.push({ done: g.already, html: `<b>${esc(g.name || "New group")}:</b> ${esc(nameList(mentors))} with ${esc(nameList(mentees))}${g.already ? ". Already set up" : ""}.` });
  });
  $("todo-block").hidden = !steps.length;
  $("todo-sub").textContent = r.groups_read === false
    ? "Your current groups couldn't be read from this save, so these steps can't tick themselves off. Set the groups up as listed."
    : "Worked out from the groups in your save. Reload after saving in FM and finished steps tick themselves off.";
  const mem = r.memory;
  $("todo-memory").hidden = !mem;
  if (mem) $("todo-memory").textContent = `Last visit${mem.game_date ? ` (${dateText(mem.game_date)})` : ""}: ${mem.set_up} of ${mem.total} group${mem.total === 1 ? "" : "s"} set up.`;
  const changes = mem ? mem.changes : [];
  $("todo-changes").hidden = !changes.length;
  $("todo-changes").innerHTML = changes.map((c) => `<li>${esc(c)}</li>`).join("");
  const slips = r.trait_warnings || [];
  $("slips").hidden = !slips.length;
  $("slip-list").innerHTML = slips.map((w) => `<li>${esc(w.text)}</li>`).join("");
  const left = steps.filter((s) => !s.done).length;
  $("todo").innerHTML = steps.map((s) => `<li class="${s.done ? "done" : ""}"><span class="box" aria-hidden="true">${s.done ? `<svg width="12" height="12" viewBox="0 0 12 12"><path d="M2 6.5l2.5 2.5L10 3" fill="none" stroke="currentColor" stroke-width="2"/></svg>` : ""}</span><span><span class="sr">${s.done ? "Done: " : "To do: "}</span>${s.html}</span></li>`).join("")
    + (left === 0 && steps.length ? `<li><p class="allset">Everything is set up. Reload after your next save to check it stays that way.</p></li>` : "");
}

function playerCell(m, sub) {
  const warn = m.role === "mentee" && seriousFlags(m).length;
  const red = m.role === "flagged";
  const promise = m.promised_game_time ? `<span class="promise" title="You promised him game time by ${esc(dateText(m.promised_game_time))}">Promised games</span>` : "";
  return `<td><span class="dot ${esc(m.role)}" aria-hidden="true"></span>${red ? `<i class="card-icon red" aria-label="Keep out"></i>` : warn ? `<i class="card-icon yellow" aria-label="Caution"></i>` : ""}<button class="pl" data-uid="${m.uid}">${esc(m.name)}</button>${promise}<span class="who-sub">${esc(sub)}</span></td>`;
}
function statCells(m) {
  const gt = m.game_time, mor = morale(m.morale);
  const minCls = m.playing === "barely" ? "warn" : "";
  const minTitle = m.playing ? ` title="${esc(PLAYING[m.playing][0])}"` : "";
  return `<td class="r">${m.age}</td>
    <td><span class="q ${qClass(m.quality)}" title="Personality ${fmt(m.quality)} of 20">${fmt(m.quality)}</span></td>
    <td class="r">${Math.round(m.influence * 100)}</td>
    <td class="r">${apps(gt)}</td>
    <td class="r ${minCls}"${minTitle}>${gt ? num(gt.minutes) : "–"}${m.playing === "barely" ? `<span class="sr"> (barely playing)</span>` : ""}</td>
    <td class="r">${rating(gt)}</td>
    <td class="${mor.cls}">${esc(mor.word)}</td>`;
}
const SHEET_HEAD = `<thead><tr><th scope="col">Player</th><th scope="col" class="r">Age</th><th scope="col">Personality</th><th scope="col" class="r"><abbr title="Say in the dressing room, 0–100">Say</abbr></th><th scope="col" class="r"><abbr title="Starts (from the bench)">Apps</abbr></th><th scope="col" class="r">Mins</th><th scope="col" class="r"><abbr title="Average rating">Av rat</abbr></th><th scope="col">Morale</th><th scope="col" class="r">Effect</th></tr></thead>`;

function renderGroups(r) {
  const none = !r.groups.length;
  $("groups-wrap").hidden = none;
  $("no-groups").hidden = !none;
  $("no-groups").textContent = none ? "No groups to suggest. You need at least one senior player with a good personality and two young players in the first team. Try raising the mentee age or lowering the mentor age above." : "";
  if (none) { $("groups").innerHTML = ""; return; }
  const hasCurrent = r.current_groups.length > 0;
  $("groups").innerHTML = `<caption class="sr">Recommended mentoring groups</caption>${SHEET_HEAD}` + r.groups.map((g, gi) => {
    const partial = hasCurrent && !g.already && g.members.some((m) => m.stays);
    const rows = g.members.map((m) => {
      const mentor = m.role === "mentor";
      const b = mentor ? null : boost(m.lift);
      const word = mentor ? "Mentor" : (m.boost || b.word);
      const sub = `${mentor ? "Mentor" : "Mentee"} · ${UNIT[m.unit]}${partial && !m.stays ? " · move into this group" : ""}`;
      return `<tr data-uid="${m.uid}">${playerCell(m, sub)}${statCells(m)}
        <td class="r ${mentor ? "mutedtxt" : b.cls}" ${mentor ? "" : `title="${signed(m.lift)} personality points (${fmt(m.quality)} now, group level ${fmt(g.signal)})"`}>${esc(word)}</td></tr>`;
    }).join("");
    return `<tbody><tr class="ghead"><th colspan="9" scope="rowgroup"><h3>${esc(g.name || "New group")}</h3><span class="strength" title="Group personality level ${fmt(g.signal)} of 20">${esc(g.strength || ratingWord(g.signal))}</span>${g.already ? `<span class="badge done">Already set up</span>` : ""}</th></tr>${rows}</tbody>`;
  }).join("");
}

function renderKeepout(r) {
  $("keepout-block").hidden = !r.flagged.length;
  $("keepout").innerHTML = r.flagged.map((p) => `
    <div class="list-row"><span><i class="card-icon red" aria-hidden="true"></i><button class="pl" data-uid="${p.uid}">${esc(p.name)}</button> <span class="mutedtxt">${p.age}, ${esc(UNIT[p.unit])}</span>
      <span class="why">${esc(p.flags.map(plainFlag).join(". "))}.</span></span>
      <span class="q ${qClass(p.quality)}" style="align-self:start">${fmt(p.quality)}</span></div>`).join("");
}

function renderProspects(r) {
  const pr = r.prospects || { promote: [], fine: [], skip: [], read: 0 };
  $("prospects-block").hidden = !pr.read;
  if (!pr.read) return;
  $("prospects").innerHTML = pr.promote.length ? pr.promote.map((p) => {
    const youth = p.game_time && p.game_time.other_minutes ? ` · ${num(p.game_time.other_minutes)} youth minutes` : "";
    return `<div class="list-row"><span><button class="pl" data-uid="${p.uid}">${esc(p.name)}</button> <span class="mutedtxt">${p.age}, ${esc(UNIT[p.unit])}${youth}</span>
      <span class="act">${esc(p.action)}.</span></span>
      <span class="up" title="${signed(p.lift)} personality points (${fmt(p.quality)} now)" style="white-space:nowrap">${boost(p.lift).word}</span></div>`;
  }).join("") : `<p class="plain">None of your youth players need promoting for mentoring right now.</p>`;
  const rest = [];
  if (pr.fine.length) rest.push(`<b>Fine where they are:</b> ${pr.fine.map((p) => esc(p.name)).join(", ")}. Their personality is already strong.`);
  if (pr.skip.length) rest.push(`<b>Not worth moving up:</b> ${pr.skip.map((p) => `<span title="${esc(p.reason)}">${esc(p.name)}</span>`).join(", ")}.`);
  $("prospects-rest").innerHTML = rest.join(" ");
  $("prospects-rest").hidden = !rest.length;
}

function renderCurrent(r) {
  $("current-block").hidden = !r.current_groups.length;
  $("current").innerHTML = r.current_groups.map((g) => {
    const bad = g.members.filter((m) => m.role === "flagged");
    const names = g.members.map((m) => `${m.role === "flagged" ? `<i class="card-icon red" aria-label="Keep out"></i>` : ""}${esc(m.name)}`).join(", ");
    const slips = g.slips || [];
    const verdict = bad.length
      ? `Contains ${bad.length === 1 ? "a player" : `${bad.length} players`} to keep out.`
      : g.members.length < 3 ? "Too small to count in game."
      : slips.length ? esc(slips.join(" ")) : "No red flags.";
    return `<div class="cg"><b>${esc(g.label)}</b>: ${names || "nobody readable"}<div class="verdict">${verdict}</div></div>`;
  }).join("");
  $("unplaced-block").hidden = !r.unplaced.length;
  $("unplaced").textContent = r.unplaced.map((p) => `${p.name} (${p.age}).${p.reason ? ` ${p.reason}` : ""}`).join(" ");
}

/* ---------------- copy plan ---------------- */
$("copy-plan").onclick = async () => {
  if (!report || !report.plan_text) return;
  toast(await copyText(report.plan_text) ? "Plan copied. Paste it into your notes or a post." : "Couldn't copy the plan.", false);
};

/* ---------------- game time arrives after the plan ---------------- */
let extrasTimer = null, extrasSeq = 0;
function watchExtras() {
  clearTimeout(extrasTimer);
  const seq = ++extrasSeq;
  if (!report || !report.extras_pending) return;
  let failures = 0;
  const tick = async () => {
    if (seq !== extrasSeq) return;
    try {
      const status = await api("/api/extras");
      if (seq !== extrasSeq) return;
      if (status.pending) { extrasTimer = setTimeout(tick, 1500); return; }
      const fresh = await api("/api/analyze", settingsBody());
      if (seq !== extrasSeq) return;
      report = fresh;
      render(false);
    } catch {
      if (++failures < 5 && seq === extrasSeq) extrasTimer = setTimeout(tick, 3000);
    }
  };
  extrasTimer = setTimeout(tick, 1200);
}
